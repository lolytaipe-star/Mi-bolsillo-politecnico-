import os
from datetime import datetime
from flask import Flask, flash, redirect, render_template, request, url_for
import libsql

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "mi-bolsillo-politecnico-secret")

TURSO_DATABASE_URL = os.environ.get(
    "TURSO_DATABASE_URL",
    "libsql://mi-bolsillo-politecnico-lolytaipe-star.aws-us-east-1.turso.io",
)
TURSO_AUTH_TOKEN = os.environ.get(
    "TURSO_AUTH_TOKEN",
    "eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9.eyJhIjoicnciLCJpYXQiOjE3OTg1NzkxNDYsImlkIjoiMDFhMmMzOTItM2IwMS03MmE4LTg5MGQtOTU0ZmU1ZjFkMzk5Iiwia2lkIjoiTzRZdDAyTE5YcDRqWkhZRW9xaWRxaVhCMENiYUZzckZpV09nWUx5NWtXRSIsInJpZCI6ImUwYzM3MWIzLWNlMDMtNDgxNS1iNmExLTgzMzEzYjZkNmM0NCJ9.bPRw_EJKJNSvE-mi-G-GJJCJXxeN1PUzJddh81EypMuIJ5kEZIdLqjCHEa8KgBqhH6hCGdL8remq4z5FBNGzCg",
)

CATEGORIAS_GASTO = ["Transporte", "Copias", "Comida", "Estudios", "Otros"]
FUENTES_INGRESO = ["Mesada", "Beca", "Trabajo", "Otro ingreso"]

_db_inicializada = False


def get_db():
    if not TURSO_DATABASE_URL or not TURSO_AUTH_TOKEN:
        raise RuntimeError("Faltan TURSO_DATABASE_URL o TURSO_AUTH_TOKEN en el entorno.")
    return libsql.connect(database=TURSO_DATABASE_URL, auth_token=TURSO_AUTH_TOKEN)


def init_db():
    conn = get_db()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS movimientos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mes TEXT NOT NULL,
            tipo TEXT NOT NULL,
            categoria TEXT NOT NULL,
            monto REAL NOT NULL,
            descripcion TEXT NOT NULL,
            fecha TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metas_mes (
            mes TEXT PRIMARY KEY,
            meta_ahorro REAL NOT NULL DEFAULT 0
        )
        """
    )
    conn.commit()


def asegurar_db():
    global _db_inicializada
    if not _db_inicializada:
        init_db()
        _db_inicializada = True


def normalizar_categoria_gasto(categoria: str) -> str:
    mapa = {
        "transporte": "Transporte",
        "copias": "Copias",
        "comida": "Comida",
        "alimentación": "Comida",
        "alimentacion": "Comida",
        "estudios": "Estudios",
        "otros": "Otros",
    }
    return mapa.get(categoria.strip().lower(), "Otros")


def evaluar_presupuesto(mes: str, meta_ahorro: float) -> dict:
    total_ingresos = 0.0
    total_gastos = 0.0
    gastos_por_categoria = {cat: 0.0 for cat in CATEGORIAS_GASTO}
    contador_movimientos = 0
    contador_gastos = 0
    movimientos = []

    conn = get_db()
    filas = conn.execute(
        """
        SELECT id, mes, tipo, categoria, monto, descripcion, fecha
        FROM movimientos
        WHERE mes = ?
        ORDER BY fecha DESC, id DESC
        """,
        (mes,),
    ).fetchall()

    for row in filas:
        mov_id, mov_mes, tipo, categoria, monto, descripcion, fecha = row
        monto_val = float(monto)
        contador_movimientos += 1

        if tipo == "INGRESO":
            total_ingresos += monto_val
        else:
            total_gastos += monto_val
            contador_gastos += 1
            cat_norm = normalizar_categoria_gasto(categoria)
            gastos_por_categoria[cat_norm] += monto_val
            categoria = cat_norm

        movimientos.append(
            {
                "id": mov_id,
                "mes": mov_mes,
                "tipo": tipo,
                "categoria": categoria,
                "monto": monto_val,
                "descripcion": descripcion,
                "fecha": fecha,
            }
        )

    saldo_disponible = total_ingresos - total_gastos
    porcentaje_gastado = (total_gastos / total_ingresos) * 100 if total_ingresos > 0 else 0.0
    ahorro_real = saldo_disponible

    promedio_gasto = (total_gastos / contador_gastos) if contador_gastos > 0 else 0.0
    promedio_ingreso = (
        total_ingresos / max(1, contador_movimientos - contador_gastos)
        if total_ingresos > 0
        else 0.0
    )

    if total_gastos > total_ingresos:
        diagnostico = "DÉFICIT"
        alerta = "Alerta crítica: tus gastos superaron tus ingresos este mes."
        badge_clase = "danger"
    elif porcentaje_gastado >= 80:
        diagnostico = "RIESGO"
        alerta = "Alerta: ya consumiste el 80% o más de tus ingresos; cuida tus fondos."
        badge_clase = "warning"
    elif ahorro_real >= meta_ahorro:
        diagnostico = "SALUDABLE"
        alerta = "Excelente: cumpliste o superaste tu meta de ahorro mensual."
        badge_clase = "success"
    else:
        diagnostico = "MODERADO"
        alerta = "Saldo positivo, pero aún no alcanzas tu meta de ahorro."
        badge_clase = "info"

    if total_gastos > 0:
        categoria_mayor = max(gastos_por_categoria, key=gastos_por_categoria.get)
        monto_mayor = gastos_por_categoria[categoria_mayor]
        recomendacion = (
            f"Tu mayor gasto fue en {categoria_mayor} (${monto_mayor:.2f}). "
            f"El próximo mes intenta recortar un 10%–15% en {categoria_mayor} para no quedarte sin fondos."
        )
    else:
        categoria_mayor = "Ninguna"
        monto_mayor = 0.0
        recomendacion = "Registra tus ingresos (mesada, beca, trabajo) y gastos para generar sugerencias."

    return {
        "mes": mes,
        "meta_ahorro": meta_ahorro,
        "total_ingresos": total_ingresos,
        "total_gastos": total_gastos,
        "saldo_disponible": saldo_disponible,
        "porcentaje_gastado": porcentaje_gastado,
        "ahorro_real": ahorro_real,
        "promedio_gasto": promedio_gasto,
        "promedio_ingreso": promedio_ingreso,
        "contador_movimientos": contador_movimientos,
        "gastos_por_categoria": gastos_por_categoria,
        "categoria_mayor": categoria_mayor,
        "monto_mayor": monto_mayor,
        "diagnostico": diagnostico,
        "alerta": alerta,
        "badge_clase": badge_clase,
        "recomendacion": recomendacion,
        "movimientos": movimientos,
    }


def resumen_vacio(mes: str, meta_ahorro: float = 0.0) -> dict:
    return {
        "mes": mes,
        "meta_ahorro": meta_ahorro,
        "total_ingresos": 0.0,
        "total_gastos": 0.0,
        "saldo_disponible": 0.0,
        "porcentaje_gastado": 0.0,
        "ahorro_real": 0.0,
        "promedio_gasto": 0.0,
        "promedio_ingreso": 0.0,
        "contador_movimientos": 0,
        "gastos_por_categoria": {cat: 0.0 for cat in CATEGORIAS_GASTO},
        "categoria_mayor": "Ninguna",
        "monto_mayor": 0.0,
        "diagnostico": "SIN DATOS",
        "alerta": "No se pudo consultar Turso en este momento; revisa las variables de entorno.",
        "badge_clase": "warning",
        "recomendacion": "Verifica TURSO_DATABASE_URL y TURSO_AUTH_TOKEN en Render.",
        "movimientos": [],
    }


@app.route("/", methods=["GET"])
def index():
    mes_actual = request.args.get("mes", datetime.now().strftime("%Y-%m"))
    meta_ahorro = 0.0
    try:
        asegurar_db()
        conn = get_db()
        fila_meta = conn.execute(
            "SELECT meta_ahorro FROM metas_mes WHERE mes = ?", (mes_actual,)
        ).fetchone()
        meta_ahorro = float(fila_meta[0]) if fila_meta else 0.0
        resumen = evaluar_presupuesto(mes_actual, meta_ahorro)
    except Exception as exc:
        app.logger.exception("Error consultando Turso en /")
        flash(f"Error de conexión con Turso: {exc}", "error")
        resumen = resumen_vacio(mes_actual, meta_ahorro)

    return render_template(
        "index.html",
        r=resumen,
        categorias_gasto=CATEGORIAS_GASTO,
        fuentes_ingreso=FUENTES_INGRESO,
        fecha_hoy=datetime.now().strftime("%Y-%m-%d"),
    )


@app.route("/meta", methods=["POST"])
def guardar_meta():
    mes = request.form.get("mes", "").strip()
    meta_raw = request.form.get("meta_ahorro", "0").strip()
    try:
        meta_ahorro = float(meta_raw)
        if not mes or meta_ahorro < 0:
            flash("Error: ingresa un mes válido y una meta mayor o igual a 0.", "error")
            return redirect(url_for("index", mes=mes or datetime.now().strftime("%Y-%m")))
    except ValueError:
        flash("Error: la meta de ahorro debe ser numérica.", "error")
        return redirect(url_for("index", mes=mes or datetime.now().strftime("%Y-%m")))

    try:
        asegurar_db()
        conn = get_db()
        conn.execute(
            """
            INSERT INTO metas_mes (mes, meta_ahorro) VALUES (?, ?)
            ON CONFLICT(mes) DO UPDATE SET meta_ahorro = excluded.meta_ahorro
            """,
            (mes, meta_ahorro),
        )
        conn.commit()
        flash(f"Meta de ahorro (${meta_ahorro:.2f}) guardada para {mes}.", "ok")
    except Exception as exc:
        app.logger.exception("Error guardando meta en Turso")
        flash(f"No se pudo guardar la meta: {exc}", "error")

    return redirect(url_for("index", mes=mes))


@app.route("/agregar", methods=["POST"])
def agregar_movimiento():
    mes = request.form.get("mes", "").strip()
    tipo = request.form.get("tipo", "").strip().upper()
    categoria = request.form.get("categoria", "").strip()
    monto_raw = request.form.get("monto", "").strip()
    descripcion = request.form.get("descripcion", "").strip()
    fecha = request.form.get("fecha", "").strip()

    if not mes or tipo not in ("INGRESO", "GASTO") or not categoria or not descripcion or not fecha:
        flash("Error: completa todos los campos obligatorios antes de guardar.", "error")
        return redirect(url_for("index", mes=mes or datetime.now().strftime("%Y-%m")))

    try:
        monto = float(monto_raw)
        if monto <= 0:
            flash("Error: el monto debe ser mayor que cero.", "error")
            return redirect(url_for("index", mes=mes))
    except ValueError:
        flash("Error: el monto debe ser un número válido.", "error")
        return redirect(url_for("index", mes=mes))

    try:
        asegurar_db()
        conn = get_db()
        conn.execute(
            """
            INSERT INTO movimientos (mes, tipo, categoria, monto, descripcion, fecha)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (mes, tipo, categoria, monto, descripcion, fecha),
        )
        conn.commit()
        flash("Movimiento guardado permanentemente en Turso.", "ok")
    except Exception as exc:
        app.logger.exception("Error guardando movimiento en Turso")
        flash(f"No se pudo guardar el movimiento: {exc}", "error")

    return redirect(url_for("index", mes=mes))


@app.route("/eliminar/<int:mov_id>", methods=["POST"])
def eliminar_movimiento(mov_id):
    mes = request.form.get("mes", datetime.now().strftime("%Y-%m"))
    try:
        asegurar_db()
        conn = get_db()
        conn.execute("DELETE FROM movimientos WHERE id = ?", (mov_id,))
        conn.commit()
        flash("Registro eliminado.", "ok")
    except Exception as exc:
        app.logger.exception("Error eliminando movimiento en Turso")
        flash(f"No se pudo eliminar el registro: {exc}", "error")

    return redirect(url_for("index", mes=mes))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)