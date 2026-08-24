from fastapi import APIRouter, Request, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from dependencies import (
    get_current_user,
    get_oidc_oauth_client,
    get_oidc_user_info,
    flash,
    get_db,
    get_translation as _,
)
from models import User, UserIdentity
from utils.user import get_user_by_provider
from utils.urls import safe_redirect, get_relative_url, get_absolute_url

router = APIRouter(prefix="/api/oidc")


@router.get("/authorize", name="oidc_authorize")
async def oidc_authorize(
    request: Request,
    next: str | None = None,
    current_user: User = Depends(get_current_user),
    oauth_client=Depends(get_oidc_oauth_client),
    client_origin: str | None = None,
):
    """Authorize OIDC provider for account linking"""
    if not oauth_client or not oauth_client.oidc:
        flash(request, _("OIDC not configured."), "error")
        redirect_url = safe_redirect(
            request,
            next_value=next,
            referer=request.headers.get("Referer"),
        )
        return RedirectResponse(redirect_url, status_code=303)

    redirect_url = safe_redirect(
        request,
        next_value=next,
        referer=request.headers.get("Referer"),
    )
    request.session["redirect_after_oidc"] = redirect_url
    if client_origin:
        request.session["oidc_link_client_origin"] = client_origin

    return await oauth_client.oidc.authorize_redirect(
        request,
        str(
            get_absolute_url(
                request, "oidc_authorize_callback", client_origin=client_origin
            )
        ),
    )


@router.get("/authorize/callback", name="oidc_authorize_callback")
async def oidc_authorize_callback(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    oauth_client=Depends(get_oidc_oauth_client),
):
    """Handle OIDC callback for account linking"""

    redirect_url = safe_redirect(
        request,
        next_value=request.session.pop("redirect_after_oidc", "/"),
        referer=None,
    )

    if not oauth_client or not oauth_client.oidc:
        flash(request, _("OIDC not configured."), "error")
        return RedirectResponse(redirect_url, status_code=303)

    try:
        request.session.pop("oidc_link_client_origin", None)
        token = await oauth_client.oidc.authorize_access_token(request)
        oidc_user_info = await get_oidc_user_info(oauth_client, token)

        if not oidc_user_info:
            flash(request, _("Failed to get user info from OIDC provider"), "error")
            return RedirectResponse(redirect_url, status_code=303)

        provider_user_id = oidc_user_info.get("sub") or oidc_user_info.get("id")
        if not provider_user_id:
            flash(request, _("OIDC provider did not return a user ID"), "error")
            return RedirectResponse(redirect_url, status_code=303)

        existing_user = await get_user_by_provider(db, "oidc", provider_user_id)
        if existing_user and existing_user.id != current_user.id:
            flash(
                request,
                _("This OIDC account is already linked to another user"),
                "error",
            )
            return RedirectResponse(redirect_url, status_code=303)

        result = await db.execute(
            select(UserIdentity).where(
                UserIdentity.user_id == current_user.id,
                UserIdentity.provider == "oidc",
            )
        )
        oidc_identity = result.scalar_one_or_none()

        metadata = {
            "email": oidc_user_info.get("email"),
            "name": oidc_user_info.get("name"),
            "picture": oidc_user_info.get("picture"),
        }

        if oidc_identity:
            oidc_identity.access_token = token.get("access_token", "")
            oidc_identity.provider_metadata = metadata
        else:
            oidc_identity = UserIdentity(
                user_id=current_user.id,
                provider="oidc",
                provider_user_id=provider_user_id,
                access_token=token.get("access_token", ""),
                provider_metadata=metadata,
            )
            db.add(oidc_identity)

        await db.commit()
        flash(request, _("OIDC account connected successfully!"), "success")

    except Exception as e:
        flash(request, _("Error connecting OIDC account."), "error")

    return RedirectResponse(redirect_url, status_code=303)
