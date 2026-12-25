---
title: Authentication
description: Set up single sign-on for Paperless-ngx with OpenID Connect, social login or a reverse proxy, plus two-factor authentication.
---

# Authentication and SSO {#sso-and-third-party-authentication-with-paperless-ngx}

By default, users log in with their Paperless-ngx username and password. You can also use an external authentication system.

## OpenID Connect and social authentication

Other authentication systems can be integrated via
the [django-allauth](https://github.com/pennersr/django-allauth) package. Once set up, users
can either log in or (optionally) sign up using any third party systems you integrate. See the
relevant [configuration settings](configuration.md#PAPERLESS_SOCIALACCOUNT_PROVIDERS) and
[django-allauth docs](https://docs.allauth.org/en/latest/socialaccount/configuration.html)
for more information.

To associate an existing Paperless-ngx account with a social account, first login with your
regular credentials and then choose "My Profile" from the user dropdown in the app and you
will see options to connect social account(s). If enabled, signup options will be available
on the login page.

As an example, to set up login via Github, the following environment variables would need to be
set:

```conf
PAPERLESS_APPS="allauth.socialaccount.providers.github"
PAPERLESS_SOCIALACCOUNT_PROVIDERS='{"github": {"APPS": [{"provider_id": "github","name": "Github","client_id": "<CLIENT_ID>","secret": "<CLIENT_SECRET>"}]}}'
```

Or, to use OpenID Connect ("OIDC"), via Keycloak in this example:

```conf
PAPERLESS_APPS="allauth.socialaccount.providers.openid_connect"
PAPERLESS_SOCIALACCOUNT_PROVIDERS='
{"openid_connect": {"APPS": [{"provider_id": "keycloak","name": "Keycloak","client_id": "paperless","secret": "<CLIENT_SECRET>","settings": { "server_url": "https://<KEYCLOAK_SERVER>/realms/<REALM>/.well-known/openid-configuration"}}]}}'
```

More details about configuration option for various providers can be found in the [allauth documentation](https://docs.allauth.org/en/latest/socialaccount/providers/index.html#provider-specifics).

## Remote User authentication

Some SSO applications and reverse proxies can pass on the user in an HTTP header. This is enabled with
[`PAPERLESS_ENABLE_HTTP_REMOTE_USER`](configuration.md#PAPERLESS_ENABLE_HTTP_REMOTE_USER). See also
[`PAPERLESS_HTTP_REMOTE_USER_HEADER_NAME`](configuration.md#PAPERLESS_HTTP_REMOTE_USER_HEADER_NAME)
and [`PAPERLESS_LOGOUT_REDIRECT_URL`](configuration.md#PAPERLESS_LOGOUT_REDIRECT_URL).

!!! warning

    Anyone who can set this header can log in as any user. Make sure your reverse proxy does not pass it on from external requests, and
    do not use this if paperless is exposed to the internet directly.

## Disabling Regular Login

Once external auth is set up, 'regular' login can be disabled with the [PAPERLESS_DISABLE_REGULAR_LOGIN](configuration.md#PAPERLESS_DISABLE_REGULAR_LOGIN) setting and / or users can be automatically
redirected with the [PAPERLESS_REDIRECT_LOGIN_TO_SSO](configuration.md#PAPERLESS_REDIRECT_LOGIN_TO_SSO) setting.

## Two-factor authentication {#mfa}

Users can enable [two-factor authentication](permissions.md#two-factor-authentication) for their own account.
