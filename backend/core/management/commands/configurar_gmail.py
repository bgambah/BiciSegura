from contextlib import suppress
from getpass import getpass
from smtplib import SMTPAuthenticationError, SMTPServerDisconnected
from socket import gaierror
from ssl import SSLCertVerificationError

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.core.mail.backends.smtp import EmailBackend
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from bicisegura_api import gmail


def explain(error):
    if isinstance(error, gaierror):
        return 'No se pudo resolver smtp.gmail.com (DNS).'
    if isinstance(error, SSLCertVerificationError):
        return 'Falló la verificación del certificado TLS.'
    if isinstance(error, TimeoutError):
        return 'Se agotó el tiempo de espera.'
    if isinstance(error, SMTPServerDisconnected):
        return 'Se cerró la conexión SMTP.'
    return type(error).__name__


class Command(BaseCommand):
    help = 'Configura Gmail en Windows y envía una prueba a la propia cuenta.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('--diagnostico', action='store_true',
                            help='Comprueba ambos puertos sin iniciar sesión ni enviar correos.')

    def connect(self, email='', password=''):
        available = False
        for port in (465, 587):
            config = gmail.gmail_settings(email, password, port)
            backend = EmailBackend(alias='gmail', host=config['EMAIL_HOST'], port=port,
                                   use_ssl=config['EMAIL_USE_SSL'], use_tls=config['EMAIL_USE_TLS'],
                                   timeout=config['EMAIL_TIMEOUT'], username=email, password=password)
            try:
                backend.open()
            except SMTPAuthenticationError:
                raise CommandError('Google rechazó el acceso. Revisa el Gmail y la contraseña de aplicación.') from None
            except OSError as exc:
                self.stderr.write(f'Puerto {port} durante la conexión o autenticación: {explain(exc)}')
                continue
            finally:
                if backend.connection is None:
                    with suppress(OSError):
                        backend.close()
            available = True
            self.stdout.write(f'Puerto {port}: conexión cifrada establecida.')
            if email:
                return backend, port
            with suppress(OSError):
                backend.close()
        if not available:
            raise CommandError('No se pudo conectar con Gmail en 465 ni 587. Prueba con otra red.')

    def handle(self, *args, **options):
        if options['diagnostico']:
            self.connect()
            return
        if not settings.DEBUG or not gmail.use_local_mail():
            raise CommandError('Solo disponible en Windows local con DEBUG y sin otro SMTP configurado.')
        email = input('Gmail personal que enviará y recibirá la prueba: ').strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError('Dirección de correo inválida.') from None
        if not email.endswith('@gmail.com'):
            raise CommandError('Usa una cuenta personal @gmail.com.')
        password = ''.join(getpass('Contraseña de aplicación de Google (oculta): ').split())
        if len(password) != 16:
            raise CommandError('Genera una contraseña de aplicación de 16 caracteres en Google.')
        backend, port = self.connect(email, password)
        # No repetir un envío si el servidor pudo haber aceptado ya el mensaje.
        try:
            message = EmailMessage('BiciSegura · Prueba de correo',
                                   'Esta cuenta enviará los enlaces de recuperación de BiciSegura.',
                                   f'BiciSegura <{email}>', [email])
            sent = backend.send_messages([message])
        except OSError as exc:
            raise CommandError(f'Puerto {port} durante el envío: {explain(exc)} Revisa tu bandeja.') from None
        finally:
            with suppress(OSError):
                backend.close()
        if sent != 1:
            raise CommandError('Gmail no aceptó el mensaje. No se guardaron los cambios.')
        try:
            gmail.save_account(email, password, port)
        except OSError:
            raise CommandError('Se envió la prueba pero Windows no pudo guardar la configuración.') from None
        self.stdout.write(self.style.SUCCESS('Gmail aceptó la prueba. Revisa tu bandeja y reinicia Django.'))
