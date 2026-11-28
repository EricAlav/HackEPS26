import json

from eval.run import corregir, main


def test_nivel1_un_elemento_por_linea(tmp_path):
    (tmp_path / "codigos.txt").write_text(
        "codigo;dot\n205/55 R16 91V;3423\n\n# comentario\n195/65 R15 91H\nbasura 123\n",
        encoding="utf-8",
    )
    res = corregir(tmp_path, 1)
    assert [r.id for r in res] == ["codigos.txt:2", "codigos.txt:5", "codigos.txt:6"]
    assert res[0].ok and res[0].resultado["dot"]["anio"] == 2023
    assert res[0].resultado["carga_max_kg"] == 615
    assert res[1].ok
    assert not res[2].ok and res[2].error


def test_nivel3_agrupa_por_subcarpeta_y_prefijo(tmp_path):
    (tmp_path / "neuA").mkdir()
    (tmp_path / "neuA" / "1.jpg").write_bytes(b"x")
    (tmp_path / "neuB_1.jpg").write_bytes(b"x")
    (tmp_path / "neuB_2.jpg").write_bytes(b"x")
    (tmp_path / "notas.txt").write_text("no es imagen")
    res = corregir(tmp_path, 3)
    assert [r.id for r in res] == ["neuA", "neuB"]
    assert all(r.nivel == 3 for r in res)


def test_excepcion_en_un_elemento_no_aborta(tmp_path, monkeypatch):
    import eval.run as run

    def explota(imagen):
        raise RuntimeError("boom")

    monkeypatch.setattr(run, "leer_flanco", explota)
    (tmp_path / "a.jpg").write_bytes(b"x")
    (tmp_path / "b.png").write_bytes(b"x")
    res = corregir(tmp_path, 2)
    assert len(res) == 2
    assert all(not r.ok and "boom" in r.error for r in res)


def test_cli_todos_escribe_json_utf8(tmp_path):
    (tmp_path / "nivel1").mkdir()
    (tmp_path / "nivel1" / "c.txt").write_text("205/55 R16 91V;3423\n", encoding="utf-8")
    (tmp_path / "nivel2").mkdir()
    (tmp_path / "nivel2" / "flanco.jpg").write_bytes(b"x")
    salida = tmp_path / "resultados.json"
    assert main([str(tmp_path), "--nivel", "todos", "--salida", str(salida)]) == 0
    datos = json.loads(salida.read_text(encoding="utf-8"))
    assert [d["nivel"] for d in datos] == [1, 2]
    assert set(datos[0]) == {"id", "nivel", "ok", "resultado", "error"}


def test_cli_carpeta_inexistente(tmp_path):
    assert main([str(tmp_path / "no-existe"), "--nivel", "1"]) == 2
