"""Envio ao Kindle por e-mail (Send to Kindle)."""
import re, smtplib, ssl
from email.message import EmailMessage

from .revisao import Falha

ENDERECO = re.compile(r'[A-Za-z0-9._+-]+@(?:free\.)?kindle\.com')


def valido(email): return bool(ENDERECO.fullmatch(email or ''))


def envia(cfg, caminho, titulo, para):
    if not cfg.smtp_host: raise Falha('o envio por e-mail não está configurado (LIBRIMEND_SMTP_*)')
    if not valido(para): raise Falha('informe um endereço @kindle.com')
    nome = re.sub(r'[^\w .-]', '', titulo).strip()[:80] or 'livro'
    m = EmailMessage(); m['From'] = cfg.smtp_usuario; m['To'] = para; m['Subject'] = nome
    m.set_content('Enviado pelo Librimend.')
    with open(caminho, 'rb') as f: m.add_attachment(f.read(), maintype='application', subtype='epub+zip', filename=nome + '.epub')
    try:
        ctx = ssl.create_default_context()
        if cfg.smtp_porta == 465: s = smtplib.SMTP_SSL(cfg.smtp_host, 465, timeout=60, context=ctx)
        else: s = smtplib.SMTP(cfg.smtp_host, cfg.smtp_porta, timeout=60); s.starttls(context=ctx)
        with s: s.login(cfg.smtp_usuario, cfg.smtp_senha); s.send_message(m)
    except smtplib.SMTPAuthenticationError: raise Falha('o servidor de e-mail recusou o usuário ou a senha') from None
    except (smtplib.SMTPException, OSError) as e: raise Falha(f'o e-mail não saiu ({type(e).__name__})') from None
