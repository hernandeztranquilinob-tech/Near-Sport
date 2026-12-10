from flask import (
    Flask, render_template, render_template_string, request, redirect,
    url_for, session, flash, abort, send_from_directory
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from pathlib import Path
from functools import wraps
from datetime import datetime
import sqlite3
import os
import uuid

BASE_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = BASE_DIR / "templates"
IMAGE_DIR = TEMPLATE_DIR / "static"

# Configuración de la aplicación Flask
app = Flask(
    __name__,
    template_folder=str(TEMPLATE_DIR),
    static_folder=str(IMAGE_DIR),
    static_url_path="/static"
)
app.secret_key = os.environ.get(
    "NEARSPORT_SECRET_KEY",
    "cambia-esta-clave-en-produccion"
)
DATABASE = BASE_DIR / "avisos.db"
UPLOAD_DIR = BASE_DIR / "uploads" / "certificados"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # Máximo 5 MB por solicitud

DEPORTIVOS = {
    1: "Tepalcates",
    2: "Herreros",
    3: "Tlatel Xochitenco",
    4: "El Pípila",
    5: "Las Flores",
}

# Cuentas administrativas iniciales: una por cada deportivo.
# Cambia estas contraseñas después de iniciar sesión por primera vez.
CUENTAS_ADMIN = [
    ("admin.tepalcates@nearsport.mx", "NearSport-Tepal-26!", "Tepalcates"),
    ("admin.herreros@nearsport.mx", "NearSport-Herreros-26!", "Herreros"),
    ("admin.tlatel@nearsport.mx", "NearSport-Tlatel-26!", "Tlatel Xochitenco"),
    ("admin.pipila@nearsport.mx", "NearSport-Pipila-26!", "El Pípila"),
    ("admin.flores@nearsport.mx", "NearSport-Flores-26!", "Las Flores"),
]

# Alias para nombres usados en el HTML que no coinciden con los archivos reales.
IMAGE_ALIASES = {
    # Los nombres coinciden con los archivos reales del ZIP.
    "imagenes/taekwondo.jpg": "imagenes/taekwondo.jpg",
    "imagenes/parque2-1.jpg": "imagenes/parque2-1.jpg",
    "imagenes/parque2-2.jpg": "imagenes/parque2-2.jpg",
}


def conectar_db():
    conexion = sqlite3.connect(DATABASE)
    conexion.row_factory = sqlite3.Row
    return conexion


def crear_tablas():
    with conectar_db() as conexion:
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                correo TEXT NOT NULL UNIQUE,
                contrasena TEXT NOT NULL,
                deportivo TEXT DEFAULT ''
            )
        """)
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS administradores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                correo TEXT NOT NULL UNIQUE,
                contrasena TEXT NOT NULL,
                deportivo TEXT NOT NULL DEFAULT 'General'
            )
        """)
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS avisos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deportivo TEXT NOT NULL,
                titulo TEXT NOT NULL,
                mensaje TEXT NOT NULL,
                fecha TEXT NOT NULL
            )
        """)
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS opiniones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deportivo TEXT NOT NULL,
                nombre TEXT NOT NULL,
                tipo TEXT DEFAULT 'Comentario',
                mensaje TEXT NOT NULL,
                fecha TEXT NOT NULL
            )
        """)
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS inscripciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deportivo TEXT NOT NULL,
                nombre TEXT NOT NULL,
                actividad TEXT NOT NULL,
                horario TEXT NOT NULL,
                fecha TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'Pendiente',
                usuario_id INTEGER,
                correo TEXT DEFAULT '',
                edad INTEGER,
                fecha_nacimiento TEXT DEFAULT '',
                telefono TEXT DEFAULT '',
                correo_contacto TEXT DEFAULT '',
                certificado_archivo TEXT DEFAULT '',
                motivo_rechazo TEXT DEFAULT ''
            )
        """)

        # Actualiza instalaciones existentes sin borrar inscripciones anteriores.
        columnas = {
            fila[1]
            for fila in conexion.execute(
                "PRAGMA table_info(inscripciones)"
            ).fetchall()
        }
        nuevas_columnas = {
            "usuario_id": "INTEGER",
            "correo": "TEXT DEFAULT ''",
            "edad": "INTEGER",
            "fecha_nacimiento": "TEXT DEFAULT ''",
            "telefono": "TEXT DEFAULT ''",
            "correo_contacto": "TEXT DEFAULT ''",
            "certificado_archivo": "TEXT DEFAULT ''",
            "motivo_rechazo": "TEXT DEFAULT ''"
        }
        for columna, tipo in nuevas_columnas.items():
            if columna not in columnas:
                conexion.execute(
                    f"ALTER TABLE inscripciones ADD COLUMN {columna} {tipo}"
                )


def fecha_actual():
    return datetime.now().strftime("%d/%m/%Y %H:%M")


def obtener_avisos(deportivo):
    with conectar_db() as conexion:
        if deportivo == "General":
            return conexion.execute(
                "SELECT * FROM avisos ORDER BY id DESC"
            ).fetchall()
        return conexion.execute(
            "SELECT * FROM avisos WHERE deportivo IN (?, 'General') ORDER BY id DESC",
            (deportivo,)
        ).fetchall()


def requiere_admin(funcion):
    @wraps(funcion)
    def decorada(*args, **kwargs):
        if not session.get("admin"):
            flash("Inicia sesión como administrador para continuar.")
            return redirect(url_for("inicio"))
        return funcion(*args, **kwargs)
    return decorada


# Flask ya registra automáticamente /static/<path:filename>.
# Se reemplaza únicamente su función para conservar los alias de imágenes,
# sin registrar una segunda ruta que provoque AssertionError.
def servir_archivo_estatico(filename):
    archivo = IMAGE_ALIASES.get(filename, filename)
    ruta = (IMAGE_DIR / archivo).resolve()

    if IMAGE_DIR.resolve() not in ruta.parents or not ruta.is_file():
        abort(404)

    return send_from_directory(str(IMAGE_DIR), archivo)


app.view_functions["static"] = servir_archivo_estatico


@app.route("/")
def inicio():
    return render_template("inicio.html")


@app.route("/registro", methods=["GET", "POST"])
def registro():
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        correo = request.form.get("correo", "").strip().lower()
        contrasena = request.form.get("contrasena", "")
        deportivo = request.form.get("deportivo", "").strip()

        if not nombre or not correo or not contrasena:
            flash("Completa todos los campos.")
            return redirect(url_for("registro"))
        try:
            with conectar_db() as conexion:
                conexion.execute(
                    """INSERT INTO usuarios (nombre, correo, contrasena, deportivo)
                       VALUES (?, ?, ?, ?)""",
                    (nombre, correo, generate_password_hash(contrasena), deportivo)
                )
            flash("Tu cuenta se creó correctamente. Ya puedes iniciar sesión.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Ese correo ya está registrado.")
            return redirect(url_for("registro"))

    return render_template_string("""
    <!DOCTYPE html><html lang="es"><head><meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Crear cuenta | NearSport</title>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
    *{box-sizing:border-box}body{margin:0;min-height:100vh;background:#f2f7ff;
    font-family:Poppins,sans-serif;color:#203354;display:grid;place-items:center;padding:20px}
    main{width:min(100%,460px);background:white;padding:32px;border-radius:22px;
    box-shadow:0 8px 28px #0752ad18}h1{color:#0752ad;text-align:center;margin-top:0}
    p{color:#64748b;text-align:center}label{display:block;margin:14px 0 6px;font-weight:600}
    input,select{width:100%;padding:13px;border:1px solid #d6e5f7;border-radius:10px;
    font:inherit}button{width:100%;margin-top:22px;padding:14px;border:0;border-radius:12px;
    background:linear-gradient(135deg,#0752ad,#1685e8);color:white;font:inherit;font-weight:600}
    a{display:block;text-align:center;color:#0752ad;margin-top:18px}
    .msg{background:#edf5ff;padding:10px;border-radius:9px;margin:8px 0}
    </style></head><body><main><h1>Crear cuenta</h1>
    <p>Regístrate para utilizar NearSport.</p>
    {% with mensajes=get_flashed_messages() %}{% for m in mensajes %}<div class="msg">{{m}}</div>{% endfor %}{% endwith %}
    <form method="POST">
      <label>Nombre completo</label><input name="nombre" maxlength="100" required>
      <label>Correo electrónico</label><input type="email" name="correo" required>
      <label>Contraseña</label><input type="password" name="contrasena" minlength="6" required>
      <label>Deportivo de interés</label><select name="deportivo">
        <option value="">Todos los deportivos</option>
        {% for d in deportivos %}<option value="{{d}}">{{d}}</option>{% endfor %}
      </select>
      <button type="submit">Crear cuenta</button>
    </form><a href="{{url_for('login')}}">Ya tengo una cuenta</a>
    <a href="{{url_for('inicio')}}">Volver al inicio</a></main></body></html>
    """, deportivos=list(DEPORTIVOS.values()))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        correo = request.form.get("correo", "").strip().lower()
        contrasena = request.form.get("contrasena", "")
        with conectar_db() as conexion:
            usuario = conexion.execute(
                "SELECT * FROM usuarios WHERE correo = ?", (correo,)
            ).fetchone()
        if usuario and check_password_hash(usuario["contrasena"], contrasena):
            session.clear()
            session["usuario_id"] = usuario["id"]
            session["usuario"] = usuario["nombre"]
            session["usuario_correo"] = usuario["correo"]
            session["deportivo"] = usuario["deportivo"] or ""
            return redirect(url_for("menu"))
        flash("Correo o contraseña incorrectos.")
    return render_template("login.html")


@app.route("/menu")
def menu():
    return render_template("menu.html")


@app.route("/cerrar_sesion")
def cerrar_sesion():
    session.clear()
    flash("Sesión cerrada.")
    return redirect(url_for("inicio"))


@app.route("/opiniones", methods=["GET", "POST"])
def opiniones():
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        tipo = request.form.get("tipo", "Opinion").strip()
        mensaje = request.form.get("mensaje", "").strip()

        # Las opiniones de esta página pertenecen al menú principal.
        deportivo = "General"

        if not nombre or not mensaje:
            flash("Escribe tu nombre y tu comentario.")
            return redirect(url_for("opiniones"))

        with conectar_db() as conexion:
            conexion.execute(
                """INSERT INTO opiniones
                   (deportivo, nombre, tipo, mensaje, fecha)
                   VALUES (?, ?, ?, ?, ?)""",
                (deportivo, nombre, tipo, mensaje, fecha_actual())
            )

        flash("¡Gracias! Tu comentario fue enviado.")
        return redirect(url_for("opiniones"))

    with conectar_db() as conexion:
        opiniones_publicadas = conexion.execute(
            """SELECT * FROM opiniones
               WHERE deportivo = 'General'
               ORDER BY id DESC"""
        ).fetchall()

    return render_template(
        "opiniones.html",
        opiniones=opiniones_publicadas
    )

@app.route("/inscribirse", methods=["POST"])
def inscribirse():
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        flash("Inicia sesión con tu cuenta de jugador antes de enviar una inscripción.")
        return redirect(url_for("login"))

    nombre = request.form.get("nombre", "").strip()
    deportivo = request.form.get("deportivo", "").strip()
    actividad = request.form.get("actividad", "").strip()
    horario = request.form.get("horario", "").strip()
    telefono = request.form.get("telefono", "").strip()
    correo_contacto = request.form.get("correo", "").strip().lower()
    fecha_nacimiento = request.form.get("fecha_nacimiento", "").strip()
    edad_texto = request.form.get("edad", "").strip()
    archivo = request.files.get("certificado_medico")

    if deportivo not in DEPORTIVOS.values():
        flash("Selecciona un deportivo válido.")
        return redirect(request.referrer or url_for("menu"))

    if not all((nombre, actividad, horario, telefono, correo_contacto, fecha_nacimiento, edad_texto)):
        flash("Completa todos los datos de la inscripción.")
        return redirect(request.referrer or url_for("menu"))

    try:
        edad = int(edad_texto)
        fecha_nacimiento_obj = datetime.strptime(
            fecha_nacimiento, "%Y-%m-%d"
        ).date()
    except ValueError:
        flash("Revisa la edad y la fecha de nacimiento.")
        return redirect(request.referrer or url_for("menu"))

    if edad < 1 or edad > 110 or fecha_nacimiento_obj > datetime.now().date():
        flash("La edad o la fecha de nacimiento no son válidas.")
        return redirect(request.referrer or url_for("menu"))

    if not archivo or not archivo.filename:
        flash("Adjunta tu certificado médico para enviar la solicitud.")
        return redirect(request.referrer or url_for("menu"))

    extension = Path(archivo.filename).suffix.lower()
    if extension not in (".pdf", ".jpg", ".jpeg", ".png"):
        flash("El certificado debe ser PDF, JPG o PNG.")
        return redirect(request.referrer or url_for("menu"))

    contenido_inicial = archivo.stream.read(8)
    archivo.stream.seek(0)
    es_pdf = extension == ".pdf" and contenido_inicial.startswith(b"%PDF")
    es_jpg = extension in (".jpg", ".jpeg") and contenido_inicial.startswith(b"\xff\xd8\xff")
    es_png = extension == ".png" and contenido_inicial.startswith(b"\x89PNG\r\n\x1a\n")
    if not (es_pdf or es_jpg or es_png):
        flash("El archivo no parece ser un PDF o imagen válido.")
        return redirect(request.referrer or url_for("menu"))

    with conectar_db() as conexion:
        usuario = conexion.execute(
            "SELECT id, correo FROM usuarios WHERE id = ?", (usuario_id,)
        ).fetchone()
        if usuario is None:
            session.clear()
            flash("Tu sesión ya no es válida. Inicia sesión nuevamente.")
            return redirect(url_for("login"))

        nombre_guardado = f"{uuid.uuid4().hex}{extension}"
        ruta_archivo = UPLOAD_DIR / nombre_guardado
        archivo.save(ruta_archivo)

        cursor = conexion.execute(
            """INSERT INTO inscripciones
               (deportivo, nombre, actividad, horario, fecha, estado,
                usuario_id, correo, edad, fecha_nacimiento, telefono,
                correo_contacto, certificado_archivo, motivo_rechazo)
               VALUES (?, ?, ?, ?, ?, 'Pendiente', ?, ?, ?, ?, ?, ?, ?, '')""",
            (deportivo, nombre, actividad, horario, fecha_actual(),
             usuario["id"], usuario["correo"], edad, fecha_nacimiento,
             telefono, correo_contacto, nombre_guardado)
        )
        inscripcion_id = cursor.lastrowid

    flash(f"Tu solicitud se envió correctamente. Tu folio es {inscripcion_id}.")
    return redirect(url_for("estado_inscripcion"))


# Clave compartida para llegar al formulario de acceso administrativo.
CLAVE_ACCESO_ADMIN = os.environ.get(
    "NEARSPORT_ADMIN_GATE_KEY",
    "NearSport-Admin-2026!"
)


@app.route("/acceso_admin", methods=["POST"])
def acceso_admin():
    clave = request.form.get("clave_acceso_admin", "")
    if clave != CLAVE_ACCESO_ADMIN:
        flash("La clave de acceso administrativo es incorrecta.")
        return redirect(url_for("inicio"))

    session.clear()
    session["admin_gate"] = True
    return redirect(url_for("registro_admin"))


@app.route("/registro_admin", methods=["GET", "POST"])
def registro_admin():
    if not session.get("admin_gate") and not session.get("admin"):
        flash("Primero introduce la clave de acceso para administradores.")
        return redirect(url_for("inicio"))

    if session.get("admin"):
        return redirect(url_for("panel_admin"))

    if request.method == "POST":
        correo = request.form.get("correo", "").strip().lower()
        contrasena = request.form.get("contrasena_admin", "")

        with conectar_db() as conexion:
            admin = conexion.execute(
                "SELECT * FROM administradores WHERE correo = ?",
                (correo,)
            ).fetchone()

        if admin and check_password_hash(admin["contrasena"], contrasena):
            session.clear()
            session["admin"] = True
            session["admin_correo"] = admin["correo"]
            session["admin_deportivo"] = admin["deportivo"]
            return redirect(url_for("panel_admin"))

        flash("Correo o contraseña administrativa incorrectos.")

    return render_template("registro_admin.html")


@app.route("/login_admin", methods=["GET", "POST"])
def login_admin():
    return redirect(url_for("registro_admin"))


@app.route("/certificado/<int:id>")
def descargar_certificado(id):
    if not session.get("usuario_id") and not session.get("admin"):
        flash("Inicia sesión para consultar este documento.")
        return redirect(url_for("login"))

    with conectar_db() as conexion:
        inscripcion = conexion.execute(
            "SELECT * FROM inscripciones WHERE id = ?", (id,)
        ).fetchone()

    if inscripcion is None or not inscripcion["certificado_archivo"]:
        abort(404)

    es_propietario = session.get("usuario_id") == inscripcion["usuario_id"]
    es_admin_autorizado = (
        session.get("admin") and
        (session.get("admin_deportivo") == "General" or
         session.get("admin_deportivo") == inscripcion["deportivo"])
    )
    if not (es_propietario or es_admin_autorizado):
        abort(403)

    return send_from_directory(
        str(UPLOAD_DIR), inscripcion["certificado_archivo"], as_attachment=True
    )


@app.route("/panel_admin")
@requiere_admin
def panel_admin():
    deportivo = session.get("admin_deportivo", "General")
    with conectar_db() as conexion:
        if deportivo == "General":
            avisos = conexion.execute(
                "SELECT * FROM avisos ORDER BY id DESC"
            ).fetchall()
            opiniones = conexion.execute(
                "SELECT * FROM opiniones ORDER BY id DESC"
            ).fetchall()
            inscripciones = conexion.execute(
                "SELECT * FROM inscripciones ORDER BY id DESC"
            ).fetchall()
        else:
            avisos = conexion.execute(
                "SELECT * FROM avisos WHERE deportivo=? ORDER BY id DESC",
                (deportivo,)
            ).fetchall()
            opiniones = conexion.execute(
                "SELECT * FROM opiniones WHERE deportivo=? ORDER BY id DESC",
                (deportivo,)
            ).fetchall()
            inscripciones = conexion.execute(
                "SELECT * FROM inscripciones WHERE deportivo=? ORDER BY id DESC",
                (deportivo,)
            ).fetchall()

    return render_template(
        "panel_admin.html", deportivo=deportivo, avisos=avisos,
        opiniones=opiniones, inscripciones=inscripciones
    )


@app.route("/publicar_aviso", methods=["POST"])
@requiere_admin
def publicar_aviso():
    titulo = request.form.get("titulo", "").strip()
    mensaje = request.form.get("mensaje", "").strip()
    if titulo and mensaje:
        with conectar_db() as conexion:
            conexion.execute(
                "INSERT INTO avisos (deportivo, titulo, mensaje, fecha) VALUES (?, ?, ?, ?)",
                (session.get("admin_deportivo", "General"), titulo, mensaje, fecha_actual())
            )
        flash("Aviso publicado correctamente.")
    else:
        flash("Escribe el título y el contenido del aviso.")
    return redirect(url_for("panel_admin"))


@app.route("/eliminar_aviso/<int:id>", methods=["POST"])
@requiere_admin
def eliminar_aviso(id):
    with conectar_db() as conexion:
        deportivo_admin = session.get("admin_deportivo", "General")
        if deportivo_admin == "General":
            conexion.execute("DELETE FROM avisos WHERE id = ?", (id,))
        else:
            conexion.execute(
                "DELETE FROM avisos WHERE id = ? AND deportivo = ?",
                (id, deportivo_admin)
            )
    flash("Aviso eliminado.")
    return redirect(url_for("panel_admin"))


@app.route("/actualizar_inscripcion/<int:id>", methods=["POST"])
@requiere_admin
def actualizar_inscripcion(id):
    estado = request.form.get("estado", "")
    motivo = request.form.get("motivo_rechazo", "").strip()
    if estado not in ("Pendiente", "Aprobada", "Rechazada"):
        abort(400)
    if estado == "Rechazada" and not motivo:
        flash("Escribe el motivo del rechazo para que el deportista pueda corregir su solicitud.")
        return redirect(url_for("panel_admin") + "#inscripciones")

    with conectar_db() as conexion:
        inscripcion = conexion.execute(
            "SELECT deportivo FROM inscripciones WHERE id = ?", (id,)
        ).fetchone()
        if inscripcion is None:
            abort(404)
        deportivo_admin = session.get("admin_deportivo", "General")
        if deportivo_admin != "General" and inscripcion["deportivo"] != deportivo_admin:
            abort(403)
        conexion.execute(
            "UPDATE inscripciones SET estado = ?, motivo_rechazo = ? WHERE id = ?",
            (estado, motivo if estado == "Rechazada" else "", id)
        )
    flash("Estado de inscripción actualizado.")
    return redirect(url_for("panel_admin") + "#inscripciones")


# Páginas de los cinco deportivos.
for numero in range(1, 6):
    app.add_url_rule(
        f"/menudedeportivo{numero}",
        endpoint=f"menudedeportivo{numero}",
        view_func=lambda n=numero: render_template(f"menudedeportivo{n}.html")
    )
    app.add_url_rule(
        f"/beneficios{numero}",
        endpoint=f"beneficios{numero}",
        view_func=lambda n=numero: render_template(f"beneficios{n}.html")
    )
    app.add_url_rule(
        f"/deportes{numero}",
        endpoint=f"deportes{numero}",
        view_func=lambda n=numero: render_template(f"deportes{n}.html")
    )
    app.add_url_rule(
        f"/ubicacion{numero}",
        endpoint=f"ubicacion{numero}",
        view_func=lambda n=numero: render_template(f"ubicacion{n}.html")
    )
    app.add_url_rule(
        f"/inscripciones{numero}",
        endpoint=f"inscripciones{numero}",
        view_func=lambda n=numero: render_template(f"inscripciones{n}.html")
    )
    app.add_url_rule(
        f"/opiniones{numero}",
        endpoint=f"opiniones{numero}",
        view_func=lambda n=numero: render_template(f"opiniones{n}.html")
    )


AVISOS_PAGINAS = {
    "avisosT": "avisosT.html",
    "avisosh": "avisosh.html",
    "avisosx": "avisosx.html",
    "avisose": "avisose.html",
    "avisosf": "avisosf.html",
}
for endpoint, archivo in AVISOS_PAGINAS.items():
    numero = {
        "avisosT": 1,
        "avisosh": 2,
        "avisosx": 3,
        "avisose": 4,
        "avisosf": 5
    }[endpoint]
    app.add_url_rule(
        f"/{endpoint}",
        endpoint=endpoint,
        view_func=lambda f=archivo, n=numero: render_template(
            f, avisos=obtener_avisos(DEPORTIVOS[n])
        )
    )


# Secciones adicionales de parques y canchas.
for categoria, cantidad in (("parque", 3), ("cancha", 3)):
    for numero in range(1, cantidad + 1):
        endpoint = f"{categoria}{numero}"
        archivo = f"{endpoint}.html"
        app.add_url_rule(
            f"/{endpoint}",
            endpoint=endpoint,
            view_func=lambda f=archivo: render_template(f)
        )


@app.route("/estado_inscripcion", methods=["GET"])
def estado_inscripcion():
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        flash("Inicia sesión para consultar tu historial de inscripciones.")
        return redirect(url_for("login"))

    with conectar_db() as conexion:
        inscripciones = conexion.execute(
            """SELECT * FROM inscripciones
               WHERE usuario_id = ? ORDER BY id DESC""",
            (usuario_id,)
        ).fetchall()

    rutas_formulario = {
        "Tepalcates": "inscripciones1",
        "Herreros": "inscripciones2",
        "Tlatel Xochitenco": "inscripciones3",
        "El Pípila": "inscripciones4",
        "Las Flores": "inscripciones5",
    }
    historial = []
    for fila in inscripciones:
        item = dict(fila)
        endpoint = rutas_formulario.get(item["deportivo"])
        item["url_formulario"] = (
            url_for(endpoint) if endpoint else url_for("menu")
        )
        historial.append(item)

    return render_template(
        "estado_inscripcion.html",
        inscripciones=historial,
        usuario=session.get("usuario", "Deportista")
    )


@app.errorhandler(404)
def pagina_no_encontrada(error):
    return "La página que buscas no existe. Verifica la dirección.", 404


def crear_cuentas_administrativas():
    """Crea las cinco cuentas iniciales sin duplicarlas."""
    with conectar_db() as conexion:
        for correo, contrasena, deportivo in CUENTAS_ADMIN:
            conexion.execute(
                """INSERT OR IGNORE INTO administradores
                   (correo, contrasena, deportivo) VALUES (?, ?, ?)""",
                (correo, generate_password_hash(contrasena), deportivo)
            )
            conexion.execute(
                "UPDATE administradores SET deportivo = ? WHERE correo = ?",
                (deportivo, correo)
            )


# Crear las tablas y las cinco cuentas al iniciar la aplicación.
crear_tablas()
crear_cuentas_administrativas()

if __name__ == "__main__":
    app.run(debug=True)