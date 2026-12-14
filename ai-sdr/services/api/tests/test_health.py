import pytest
from fastapi.testclient import TestClient

from sdr_api.core.config import Settings
from sdr_api.main import create_app


def test_liveness_responde_ok(unreachable_settings: Settings) -> None:
    with TestClient(create_app(unreachable_settings)) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_retorna_503_e_nomeia_a_dependencia_que_falhou(
    unreachable_settings: Settings,
) -> None:
    with TestClient(create_app(unreachable_settings)) as client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "error"
    assert body["checks"]["database"]["status"] == "error"
    assert body["checks"]["redis"]["status"] == "error"
    # Nenhum detalhe de conexão (host, senha) vaza na resposta.
    assert "pass" not in response.text


def test_request_id_e_propagado_ou_gerado(unreachable_settings: Settings) -> None:
    with TestClient(create_app(unreachable_settings)) as client:
        echoed = client.get("/health", headers={"X-Request-ID": "abc-123"})
        generated = client.get("/health", headers={"X-Request-ID": "invalido com espaco"})
    assert echoed.headers["X-Request-ID"] == "abc-123"
    assert generated.headers["X-Request-ID"] != "invalido com espaco"
    assert len(generated.headers["X-Request-ID"]) == 32


@pytest.mark.integration
def test_readiness_ok_com_postgres_e_redis_reais(live_settings: Settings) -> None:
    with TestClient(create_app(live_settings)) as client:
        response = client.get("/health/ready")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ok"
