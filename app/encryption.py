from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

# For secrets the app has to read back, unlike passwords and tokens, which are only hashed.
fernet = Fernet(settings.SECRETS_ENCRYPTION_KEY)


def encrypt(secret: str) -> str:
    return fernet.encrypt(secret.encode()).decode()


# None if the server's key was changed since; the user then saves the secret again.
def decrypt(encrypted_secret: str) -> str | None:
    try:
        return fernet.decrypt(encrypted_secret.encode()).decode()
    except InvalidToken:
        return None
