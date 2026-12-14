"""Envío de enlaces de recuperación por HTTPS en alojamientos sin SMTP."""
import json
import os
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class BrevoBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            payload = {
                'sender': {'name': 'BiciSegura', 'email': message.from_email},
                'to': [{'email': address} for address in message.to],
                'subject': message.subject, 'textContent': message.body,
            }
            request = Request('https://api.brevo.com/v3/smtp/email',
                              data=json.dumps(payload).encode(),
                              headers={'Content-Type': 'application/json', 'api-key': os.environ['BREVO_API_KEY']})
            try:
                with urlopen(request, timeout=settings.EMAIL_TIMEOUT) as response:
                    if response.status != 201:
                        raise OSError('Brevo no aceptó el mensaje.')
                    sent += 1
            except OSError:
                if not self.fail_silently:
                    raise
        return sent
