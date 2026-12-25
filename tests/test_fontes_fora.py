"""D61: fonte pública fora do ar vira aviso e saída 75; erro real continua falhando."""
from __future__ import annotations

import json

import httpx
import pytest

from slf import cli, config, raw
from slf.http import fonte_fora_do_ar


def _requisicao(status: int) -> httpx.HTTPStatusError:
    pedido = httpx.Request("GET", "https://exemplo.test/x")
    resposta = httpx.Response(status, request=pedido)
    return httpx.HTTPStatusError(f"HTTP {status}", request=pedido, response=resposta)


@pytest.mark.parametrize("erro, fora", [
    (httpx.ConnectError("CERTIFICATE_VERIFY_FAILED: hostname mismatch"), True),
    (httpx.ConnectTimeout("timeout"), True),
    (httpx.ReadTimeout("timeout"), True),
    (httpx.RemoteProtocolError("conexão caiu"), True),
    (httpx.TooManyRedirects("loop", request=httpx.Request("GET", "https://exemplo.test")), True),
    (_requisicao(429), True),
    (_requisicao(500), True),
    (_requisicao(503), True),
    (_requisicao(404), False),
    (_requisicao(403), False),
    (httpx.UnsupportedProtocol("ftp://exemplo.test"), False),
    (ValueError("o TCE-SP devolveu algo que não é lista"), False),
    (RuntimeError("bug no coletor"), False),
])
def test_classificacao_fonte_fora_do_ar(erro, fora):
    assert fonte_fora_do_ar(erro) is fora


def _isolar(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "DIAG", tmp_path / "diagnostico")
    monkeypatch.setattr(raw, "RAW", tmp_path / "raw")


def _status():
    return json.loads((config.DATA / "coleta-status.json").read_text(encoding="utf-8"))


def test_coletar_so_com_fonte_fora_do_ar_sai_75_e_registra_status(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    from slf.coletores import transferegov

    def fora():
        raise httpx.ConnectError("CERTIFICATE_VERIFY_FAILED: hostname mismatch")

    monkeypatch.setattr(transferegov, "coletar", fora)
    with pytest.raises(SystemExit) as saiu:
        cli.main(["coletar", "transferegov"])
    assert saiu.value.code == cli.EXIT_FONTE_FORA == 75
    status = _status()
    assert status["situacao"] == "pulada"
    assert status["coletadas"] == [] and status["ignoradas"] == []
    assert status["falhas"] == [{
        "fonte": "transferegov",
        "fora_do_ar": True,
        "erro": "ConnectError: CERTIFICATE_VERIFY_FAILED: hostname mismatch",
    }]


def test_coletar_parcial_com_fonte_fora_do_ar_sai_75(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    from slf.coletores import siconfi, transferegov

    monkeypatch.setattr(transferegov, "coletar", lambda: object())
    monkeypatch.setattr(siconfi, "coletar", lambda: (_ for _ in ()).throw(httpx.ReadTimeout("timeout")))
    with pytest.raises(SystemExit) as saiu:
        cli.main(["coletar", "transferegov", "siconfi"])
    assert saiu.value.code == 75
    status = _status()
    assert status["situacao"] == "com_fontes_fora"
    assert status["coletadas"] == ["transferegov"]
    assert [f["fonte"] for f in status["falhas"]] == ["siconfi"]


@pytest.mark.parametrize("falha", [ValueError("JSON inválido"), RuntimeError("bug no código")])
def test_coletar_erro_real_sai_1(tmp_path, monkeypatch, falha):
    _isolar(tmp_path, monkeypatch)
    from slf.coletores import transferegov

    def quebrou():
        raise falha

    monkeypatch.setattr(transferegov, "coletar", quebrou)
    with pytest.raises(SystemExit) as saiu:
        cli.main(["coletar", "transferegov"])
    assert saiu.value.code == 1
    status = _status()
    assert status["situacao"] == "erro"
    assert status["falhas"][0]["fora_do_ar"] is False


def test_coletar_erro_real_e_fonte_fora_juntos_sai_1(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    from slf.coletores import siconfi, transferegov

    monkeypatch.setattr(transferegov, "coletar", lambda: (_ for _ in ()).throw(ValueError("dado inválido")))
    monkeypatch.setattr(siconfi, "coletar", lambda: (_ for _ in ()).throw(httpx.ConnectError("sem rede")))
    with pytest.raises(SystemExit) as saiu:
        cli.main(["coletar", "transferegov", "siconfi"])
    assert saiu.value.code == 1
    status = _status()
    assert status["situacao"] == "erro"
    assert {f["fonte"]: f["fora_do_ar"] for f in status["falhas"]} == {
        "transferegov": False, "siconfi": True}


def _dar_coleta_boa(fonte: str) -> None:
    pasta = raw.RAW / fonte / "2026-12-17T031909"
    pasta.mkdir(parents=True)
    (pasta / "_OK").write_text("", encoding="utf-8")


def _gravar_status(falhas: list[dict]) -> None:
    config.DATA.mkdir(parents=True, exist_ok=True)
    (config.DATA / "coleta-status.json").write_text(
        json.dumps({"situacao": "pulada", "falhas": falhas}, ensure_ascii=False), encoding="utf-8")


def test_verificar_fontes_ok_quando_todas_tem_coleta(tmp_path, monkeypatch, capsys):
    _isolar(tmp_path, monkeypatch)
    from slf.processar import FONTES
    for fonte in FONTES:
        _dar_coleta_boa(fonte)
    cli.main(["verificar-fontes"])
    assert "Todas as fontes têm coleta." in capsys.readouterr().out


def test_verificar_fontes_sai_75_quando_falta_so_fonte_fora_do_ar(tmp_path, monkeypatch, capsys):
    _isolar(tmp_path, monkeypatch)
    from slf.processar import FONTES
    for fonte in FONTES:
        if fonte != "pncp":
            _dar_coleta_boa(fonte)
    _gravar_status([{"fonte": "pncp", "fora_do_ar": True, "erro": "ConnectError: SSL"}])
    with pytest.raises(SystemExit) as saiu:
        cli.main(["verificar-fontes"])
    assert saiu.value.code == 75
    saida = capsys.readouterr().out
    assert "fora do ar" in saida and "pncp" in saida


def test_verificar_fontes_sai_1_quando_falta_fonte_sem_registro_externo(tmp_path, monkeypatch, capsys):
    _isolar(tmp_path, monkeypatch)
    from slf.processar import FONTES
    for fonte in FONTES:
        if fonte != "pncp":
            _dar_coleta_boa(fonte)
    _gravar_status([{"fonte": "pncp", "fora_do_ar": False, "erro": "ValueError: JSON inválido"}])
    with pytest.raises(SystemExit) as saiu:
        cli.main(["verificar-fontes"])
    assert saiu.value.code == 1
    assert "Fontes sem coleta: pncp" in capsys.readouterr().out


def test_verificar_fontes_sai_1_quando_falta_fonte_nao_registrada(tmp_path, monkeypatch, capsys):
    _isolar(tmp_path, monkeypatch)
    from slf.processar import FONTES
    for fonte in FONTES:
        if fonte not in ("pncp", "tce"):
            _dar_coleta_boa(fonte)
    _gravar_status([{"fonte": "pncp", "fora_do_ar": True, "erro": "ConnectError: SSL"}])
    with pytest.raises(SystemExit) as saiu:
        cli.main(["verificar-fontes"])
    assert saiu.value.code == 1
    assert "Fontes sem coleta: pncp, tce" in capsys.readouterr().out


def test_verificar_fontes_sai_1_sem_arquivo_de_status(tmp_path, monkeypatch, capsys):
    _isolar(tmp_path, monkeypatch)
    from slf.processar import FONTES
    for fonte in FONTES:
        if fonte != "pncp":
            _dar_coleta_boa(fonte)
    with pytest.raises(SystemExit) as saiu:
        cli.main(["verificar-fontes"])
    assert saiu.value.code == 1
    assert "Fontes sem coleta: pncp" in capsys.readouterr().out
