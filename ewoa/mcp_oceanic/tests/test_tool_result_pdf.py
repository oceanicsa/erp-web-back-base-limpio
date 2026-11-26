# pylint: disable=redefined-outer-name

from ewoa.mcp_oceanic.protocol.tool_result import construir_resultado_tool


def test_call_tool_incluye_resource_y_sin_base64_en_texto():
    salida = {
        "resumen": "Informe listo.",
        "datos": {
            "filas": [],
            "entrega_pdf": {
                "filename": "cuadre.pdf",
                "content_type": "application/pdf",
                "pdf_base64": "JVBERi0x",
                "url_descarga": "https://ejemplo.test/mcp-oceanic/pdf/abc/",
            },
        },
    }
    out = construir_resultado_tool(salida)
    tipos = {b["type"] for b in out["content"]}
    assert "text" in tipos
    assert "resource" in tipos
    assert "resource_link" in tipos
    assert "JVBERi0x" not in out["content"][0]["text"]
    assert out["structuredContent"]["entrega_pdf"].get("pdf_base64") is None
    blob = next(
        b for b in out["content"] if b["type"] == "resource"
    )["resource"]["blob"]
    assert blob == "JVBERi0x"
