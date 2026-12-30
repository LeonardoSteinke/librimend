"""Configuração, toda por variáveis de ambiente (ver .env.example)."""
import os


def _txt(nome, padrao=''): return os.environ.get('LIBRIMEND_' + nome, '').strip() or padrao


class Config:
    def __init__(self):
        self.dados = _txt('DADOS', 'dados')
        self.dicionario = _txt('DICIONARIO') or None
        self.exportar = _txt('EXPORTAR').lower() in ('1', 'sim', 'true')
        self.guardar_dias = int(_txt('GUARDAR_DIAS', '0'))
        # IA
        self.ia = _txt('IA', 'nenhuma').lower()
        self.ia_url = _txt('IA_URL', 'https://api.openai.com/v1').rstrip('/')
        self.ia_chave = _txt('IA_CHAVE')
        self.ia_modelo = _txt('IA_MODELO')
        # API
        self.api_token = _txt('API_TOKEN')
        self.api_host = _txt('API_HOST', '127.0.0.1')
        self.api_porta = int(_txt('API_PORTA', '8090'))
        self.webhook = _txt('WEBHOOK')
        self.webhook_token = _txt('WEBHOOK_TOKEN')
        # Telegram
        self.telegram_token = _txt('TELEGRAM_TOKEN')
        self.telegram_ids = {int(x) for x in _txt('TELEGRAM_IDS').replace(',', ' ').split()}
        # Envio ao Kindle
        self.smtp_host = _txt('SMTP_HOST')
        self.smtp_porta = int(_txt('SMTP_PORTA', '587'))
        self.smtp_usuario = _txt('SMTP_USUARIO')
        self.smtp_senha = _txt('SMTP_SENHA')
        self.kindle = _txt('KINDLE_EMAIL')
