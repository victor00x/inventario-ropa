import streamlit as st
import firebase_admin
from firebase_admin import credentials
from firebase_admin import firestore
import time
# --- NUEVOS IMPORTS PARA CÁMARA ---
from PIL import Image
import cv2
import numpy as np
from pyzbar.pyzbar import decode

# --- 1. CONEXIÓN A FIREBASE ---
# Verificamos si ya está conectado para no romper la app al recargar
if not firebase_admin._apps:
    try:
        cred = credentials.Certificate("serviceAccountKey.json")
        firebase_admin.initialize_app(cred)
    except Exception as e:
        st.error(f"Error de conexión: {e}")

db = firestore.client()

# --- 2. GESTIÓN DE SESIÓN ---
if 'usuario' not in st.session_state:
    st.session_state.usuario = None
if 'rol' not in st.session_state:
    st.session_state.rol = None

def cerrar_sesion():
    st.session_state.usuario = None
    st.session_state.rol = None
    st.rerun()

# --- 3. PANTALLA: LOGIN ---
def mostrar_login():
    st.title("🔐 Acceso al Sistema")
    
    with st.form("login_form"):
        usuario = st.text_input("Usuario")
        password = st.text_input("Contraseña", type="password")
        submitted = st.form_submit_button("Entrar")
        
        if submitted:
            users_ref = db.collection('usuarios')
            query = users_ref.where('usuario', '==', usuario).where('password', '==', password).stream()
            
            usuario_encontrado = False
            for doc in query:
                data = doc.to_dict()
                st.session_state.usuario = data['usuario']
                st.session_state.rol = data['rol']
                usuario_encontrado = True
                st.success(f"¡Bienvenido {data['usuario']}!")
                time.sleep(1)
                st.rerun()
            
            if not usuario_encontrado:
                st.error("Usuario o contraseña incorrectos")

# --- 4. PANTALLA: VENDEDOR (PUNTO DE VENTA) ---
def interfaz_vendedor():
    st.sidebar.title(f"Hola, {st.session_state.usuario}")
    st.sidebar.info("Rol: Vendedor")
    
    if st.sidebar.button("Cerrar Sesión"):
        cerrar_sesion()
    
    st.title("🛒 Punto de Venta")
    
    # 1. Buscador de Productos
    st.subheader("Buscar Prenda")
    busqueda = st.text_input("Buscar por nombre o código (Ej: Camisa)")
    
    # 2. Obtenemos productos de Firebase
    docs = db.collection('productos').stream()
    productos_encontrados = []
    
    for doc in docs:
        data = doc.to_dict()
        data['id'] = doc.id # Guardamos el ID secreto del documento para poder editarlo luego
        # Filtro simple: si lo que escribiste está en el nombre o código
        if busqueda.lower() in data['nombre'].lower() or busqueda.lower() in data.get('codigo', '').lower():
            productos_encontrados.append(data)
    
    # 3. Mostrar resultados y Vender
    if busqueda:
        if productos_encontrados:
            for prod in productos_encontrados:
                with st.expander(f"{prod['nombre']} - {prod['talla']} ({prod['color']}) | Stock: {prod['stock']}"):
                    col1, col2, col3 = st.columns(3)
                    col1.metric("Precio", f"Bs {prod['precio']}")
                    col2.metric("Stock Disponble", prod['stock'])
                    
                    # Formulario de Venta para este producto
                    with st.form(key=f"venta_{prod['id']}"):
                        cantidad_venta = st.number_input("Cantidad a vender", min_value=1, max_value=int(prod['stock']), step=1)
                        boton_vender = st.form_submit_button("💰 Cobrar y Descontar")
                        
                        if boton_vender:
                            # LOGICA DE VENTA
                            nuevo_stock = int(prod['stock']) - cantidad_venta
                            
                            # Actualizamos Firebase
                            db.collection('productos').document(prod['id']).update({
                                'stock': nuevo_stock
                            })
                            
                            # Opcional: Guardar registro de venta en historial
                            db.collection('ventas').add({
                                'producto': prod['nombre'],
                                'codigo': prod.get('codigo', 'S/C'),
                                'cantidad': cantidad_venta,
                                'total': cantidad_venta * prod['precio'],
                                'vendedor': st.session_state.usuario,
                                'fecha': firestore.SERVER_TIMESTAMP
                            })
                            
                            st.success(f"¡Venta exitosa! Quedan {nuevo_stock} unidades.")
                            time.sleep(1.5)
                            st.rerun()
        else:
            st.warning("No se encontraron prendas con ese nombre.")
    else:
        st.info("👆 Escribe algo arriba para buscar productos.")

# --- FUNCIÓN AUXILIAR PARA LEER CÓDIGOS ---
def decodificar_imagen(image_upload):
    try:
        # Convertir la imagen de Streamlit a un formato que Python entienda
        file_bytes = np.asarray(bytearray(image_upload.read()), dtype=np.uint8)
        opencv_image = cv2.imdecode(file_bytes, 1)
        
        # Buscar códigos
        detectedBarcodes = decode(opencv_image)
        
        if not detectedBarcodes:
            return None
        else:
            for barcode in detectedBarcodes:
                if barcode.data!="":
                   return barcode.data.decode("utf-8")
    except Exception as e:
        st.error(f"Error al leer: {e}")
        return None

# --- 5. PANTALLA: ADMINISTRADOR (CON ESCÁNER) ---
def interfaz_admin():
    st.sidebar.title(f"Jefe: {st.session_state.usuario}")
    st.sidebar.warning("Rol: Administrador Total")
    
    menu = st.sidebar.radio("Menú", ["📦 Inventario", "📊 Reportes", "👥 Usuarios"])
    
    if st.sidebar.button("Cerrar Sesión"):
        cerrar_sesion()
    
    # --- SECCIÓN INVENTARIO ---
    if menu == "📦 Inventario":
        st.title("Gestión de Inventario")
        
        tab1, tab2 = st.tabs(["➕ Agregar con Escáner", "📋 Ver Todo"])
        
        # Pestaña 1: Alta de productos
        with tab1:
            st.subheader("Registrar Nueva Prenda")
            
            # --- SECCIÓN DEL ESCÁNER ---
            st.info("📸 Si la prenda tiene etiqueta, activa la cámara.")
            usar_camara = st.checkbox("Activar Escáner de Código de Barras")
            codigo_escaneado = ""
            
            if usar_camara:
                imagen_capturada = st.camera_input("Apunta al código")
                if imagen_capturada:
                   resultado = decodificar_imagen(imagen_capturada)
                   if resultado:
                       codigo_escaneado = resultado
                       st.success(f"¡Código detectado!: {codigo_escaneado}")
                   else:
                       st.warning("No se vio ningún código. Intenta acercarte más o mejorar la luz.")

            st.divider()

            # --- FORMULARIO PRINCIPAL ---
            with st.form("form_alta_producto"):
                # Si el escáner encontró algo, lo pone aquí automáticamente
                codigo_final = st.text_input("Código de Barras / SKU", value=codigo_escaneado)
                
                col1, col2 = st.columns(2)
                nombre = col1.text_input("Nombre (Ej: Jeans Slim)")
                categoria = col2.selectbox("Categoría", ["Pantalones", "Camisas", "Poleras", "Accesorios"])
                
                col3, col4, col5 = st.columns(3)
                talla = col3.selectbox("Talla", ["XS", "S", "M", "L", "XL", "32", "34", "36"])
                color = col4.text_input("Color")
                precio = col5.number_input("Precio Venta (Bs)", min_value=0.0)
                stock = st.number_input("Stock Inicial", min_value=1, step=1)
                
                submitted = st.form_submit_button("Guardar Producto")
                
                if submitted:
                    if nombre and precio > 0:
                        # Si no escaneó nada, generamos uno automático
                        if not codigo_final:
                             codigo_final = f"{categoria[:3].upper()}-{nombre[:3].upper()}-{talla}"

                        # Guardar en Firebase
                        db.collection('productos').add({
                            'codigo': codigo_final,
                            'nombre': nombre,
                            'categoria': categoria,
                            'talla': talla,
                            'color': color,
                            'precio': precio,
                            'stock': stock,
                            'fecha_creacion': firestore.SERVER_TIMESTAMP
                        })
                        st.success(f"✅ ¡{nombre} agregado!")
                    else:
                        st.warning("⚠️ Faltan datos obligatorios.")

        # Pestaña 2: Ver lista
        with tab2:
            st.subheader("Listado de Productos")
            docs = db.collection('productos').stream()
            lista_productos = [doc.to_dict() for doc in docs]
            if lista_productos:
                st.dataframe(lista_productos)
            else:
                st.info("Sin productos.")

    elif menu == "📊 Reportes":
        st.title("💰 Reporte de Ventas")
        ventas_ref = db.collection('ventas').order_by('fecha', direction=firestore.Query.DESCENDING).stream()
        lista_ventas = []
        total_ingresos = 0
        for doc in ventas_ref:
            venta = doc.to_dict()
            if 'fecha' in venta and venta['fecha']:
                venta['fecha'] = venta['fecha'].strftime('%Y-%m-%d %H:%M')
            lista_ventas.append(venta)
            total_ingresos += venta.get('total', 0)
        
        col1, col2 = st.columns(2)
        col1.metric("Ventas Realizadas", len(lista_ventas))
        col2.metric("Ingresos Totales", f"Bs {total_ingresos:.2f}")
        st.divider()
        if lista_ventas:
            st.dataframe(lista_ventas)

    elif menu == "👥 Usuarios":
        st.title("Gestión de Personal")
        st.write("Próximamente...")

# --- 6. CONTROLADOR PRINCIPAL ---
def main():
    if st.session_state.usuario is None:
        mostrar_login()
    elif st.session_state.rol == 'admin':
        interfaz_admin()
    elif st.session_state.rol == 'vendedor':
        interfaz_vendedor()

# --- ¡ESTA ES LA LÍNEA QUE FALTABA! ---
if __name__ == "__main__":
    main()
