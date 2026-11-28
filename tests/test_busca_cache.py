import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from busca import _CACHE_SCHEMA_VERSION, _cache_get


class BuscaCacheTest(TestCase):
    def test_ttl_aceita_datas_com_e_sem_fuso(self):
        resultados = [{"titulo": "Dom Casmurro"}]
        payload = json.dumps({
            "_cache_schema_version": _CACHE_SCHEMA_VERSION,
            "resultados": resultados,
        })
        agora = datetime.now(timezone.utc)

        for idade, esperado in [(5, resultados), (90, None)]:
            data = agora - timedelta(minutes=idade)
            for criado_em in (data.replace(tzinfo=None), data.astimezone(timezone(timedelta(hours=-3)))):
                with self.subTest(idade=idade, criado_em=criado_em):
                    sessao = Mock()
                    sessao.exec.return_value.first.return_value = SimpleNamespace(
                        criado_em=criado_em,
                        resultados_json=payload,
                    )
                    self.assertEqual(_cache_get("Dom Casmurro", sessao, minutos=60), esperado)
