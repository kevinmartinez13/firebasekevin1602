from django.shortcuts import render, redirect
from django.contrib import messages
from firebase_admin import auth, firestore
from PROYECTO_SENA.firebase_config import initialize_firebase
from functools import wraps
import requests
import os

# Inicializar Firebase
db = initialize_firebase()


# ---------------- REGISTRO ----------------
def registro_usuario(request):
    mensaje = None

    if request.method == "POST":
        email = request.POST.get("email")
        password = request.POST.get("password")

        try:
            user = auth.create_user(
                email=email,
                password=password
            )

            db.collection("perfiles").document(user.uid).set({
                "email": email,
                "uid": user.uid,
                "rol": "aprendiz",
                "estado": "Activa",
                "fecha_registro": firestore.SERVER_TIMESTAMP
            })

            mensaje = f"Usuario registrado correctamente con UID: {user.uid}"

        except Exception as e:
            mensaje = f"Error: {str(e)}"

    return render(request, "registro.html", {"mensaje": mensaje})


# ---------------- DECORADOR ----------------
def login_required_firebase(view_func):

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):

        if 'uid' not in request.session:
            messages.warning(request, "Acceso denegado, no has iniciado sesión 🔴")
            return redirect('login')

        return view_func(request, *args, **kwargs)

    return _wrapped_view


# ---------------- LOGIN ----------------
def iniciar_sesion(request):

    if 'uid' in request.session:
        return redirect('dashboard')

    if request.method == 'POST':
        email = request.POST.get('email')
        password = request.POST.get('password')
        api_key = os.getenv('FIRE_WEB_API_KEY')

        url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={api_key}"

        payload = {
            "email": email,
            "password": password,
            "returnSecureToken": True
        }

        try:
            response = requests.post(url, json=payload)
            data = response.json()

            if response.status_code == 200:
                request.session['uid'] = data['localId']
                request.session['email'] = data['email']
                request.session['idToken'] = data['idToken']

                messages.success(request, "🟢 Bienvenido a nuestro sistema")
                return redirect('dashboard')

            else:
                error_msg = data.get('error', {}).get('message', 'UNKNOWN_ERROR')

                errores_comunes = {
                    'INVALID_LOGIN_CREDENTIALS': 'La contraseña es incorrecta o el correo no es válido.',
                    'EMAIL_NOT_FOUND': 'Este correo no está registrado en el sistema.',
                    'USER_DISABLED': 'Esta cuenta ha sido inhabilitada por el administrador.',
                    'TOO_MANY_ATTEMPTS_TRY_LATER': 'Demasiados intentos fallidos. Espere unos minutos.'
                }

                mensaje_usuario = errores_comunes.get(
                    error_msg,
                    "Error de autenticación, revise sus datos"
                )

                messages.error(request, mensaje_usuario)

        except requests.exceptions.RequestException:
            messages.error(request, "Error de conexión con el servidor")
        except Exception as e:
            messages.error(request, f"Error inesperado: {str(e)}")

    return render(request, 'login.html')


# ---------------- LOGOUT ----------------
def cerrar_sesion(request):
    request.session.flush()
    messages.info(request, "Has cerrado sesión completamente")
    return redirect('login')


# ---------------- DASHBOARD ----------------
@login_required_firebase
def dashboard(request):

    uid = request.session.get('uid')
    datos_usuario = {}

    try:
        doc_ref = db.collection('perfiles').document(uid)
        doc = doc_ref.get()

        if doc.exists:
            datos_usuario = doc.to_dict()
        else:
            datos_usuario = {
                'email': request.session.get('email'),
                'uid': request.session.get('uid'),
                'rol': 'aprendiz',
                'estado': 'Activa'
            }

    except Exception:
        messages.error(request, "Error al cargar los datos de la BD")

    return render(request, 'dashboard.html', {'datos': datos_usuario})

@login_required_firebase
def listar_tareas(request):
    """
    READ: Recuperar todas las tareas del usuario que esten en firebase
    """

    uid = request.session.get('uid')
    tareas = []

    try:
        #Filtrar por el uid del usuario
        docs = db.collection('tareas').where('usuario_id', '==', uid).stream()
        for doc in docs:
            tarea = doc.to_dict()
            tarea['id'] = doc.id
            tareas.append(tarea)
    except Exception as e:
        messages.error(request, f"Hubo un error al obtener las tareas: {e}")

    return render(request, 'tareas/listar.html', {'tareas': tareas})


@login_required_firebase
def crear_tarea(request):
    """
    CREATE: Recibimos los datos del formulario y los almacenamos
    """

    if request.method == 'POST':
        titulo = request.POST.get('titulo')
        descripcion = request.POST.get('descripcion')
        uid = request.session.get('uid')

        try:
            db.collection('tareas').add()({
                'titulo': titulo,
                'descripcion': descripcion,
                'usuario_id': uid,
                'fecha_creacion': firestore.SERVER_TIMESTAMP
            })
            messages.success(request, "Tarea creada con exito")
            return redirect('listar_tareas')
        except Exception as e:
            messages.error(request, f"Hubo un error al crear la tarea: {e}")

    return render(request, 'tareas/crear.html')

@login_required_firebase
def eliminar_tarea(request, tarea_id):
    """
    DELETE: Elimina un documento esecifico por su ID
    """

    try:
        db.collection('tareas').document(tarea_id).delete()
        messages.success(request, "Tarea eliminada con exito")
    except Exception as e:
        messages.error(request, f"Hubo un error al eliminar la tarea: {e}")

    return redirect('listar_tareas')

@login_required_firebase
def editar_tarea(request, tarea_id):
    """
    UPDATE: Recupera los datos de la tarea especifica y actualiza los campos en firebase 
    """
    uid = request.session.get('uid')
    tarea_ref = db.collection('tareas').document(tarea_id)

    try:
        doc = tarea_ref.get()
        if not doc.exists:
            messages.error(request, "La tarea no existe")
            return redirect('listar_tareas')
        tarea_data = doc.to_dict()
        if tarea_data.get('usuario_id') != uid:
            messages.error(request, "No tienes permiso para editar esta tarea")
            return redirect('listar_tareas')
        
        if request.method == 'POST':
            nuevo_titulo = request.POST.get('titulo')
            nueva_desc = request.POST.get('descripcion')
            nuevo_estado = request.POST.get('estado')

            tarea_ref.update({
                'titulo': nuevo_titulo,
                'descripcion': nueva_desc,
                'estado': nuevo_estado,
                'fecha_actualizacion': firestore.SERVER_TIMESTAMP
            })
            messages.success(request, "🟢Tarea actualizada con exito")
            return redirect('listar_tareas')
    except Exception as e:
            messages.error(request, f"Hubo un error al actualizar la tarea: {e}")
            return redirect('listar_tareas')

    return render(request, 'tareas/editar.html', {'tarea': tarea_data, 'id': tarea_id})    
    