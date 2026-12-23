

# Dimensiones propuestas de la cancha coordenadas desde la esquina inferior izquierda.
CANCHA_ANCHO = 100.0
CANCHA_ALTO = 60.0
ARCO_Y_CENTRO = 30.0
ARCO_MITAD_ANCHO = 5.0

# Frecuencia y duración de cada tick.
TICK_HZ = 10
DT = 1.0 / TICK_HZ

# Códigos persistidos de formación: equilibrada=1, defensiva=2, ofensiva=3.
FORMACION_EQUILIBRADA = 1
FORMACION_DEFENSIVA = 2
FORMACION_OFENSIVA = 3

# Valores propuestos para movimiento y pelota.
VEL_MAX = 10.0
PELOTA_VEL_MAX = 30.0
PELOTA_FRICCION = 0.98
PELOTA_VEL_MIN = 0.1

RADIO_JUGADOR = 1.0
RADIO_PELOTA = 0.5
RADIO_PATEO = RADIO_JUGADOR + RADIO_PELOTA
RADIO_PATEO_BONUS_CONTROL = 1.5

# Propuesta de balance: 10 ticks con agilidad 0, hasta 1 tick con agilidad 100.
COOLDOWN_PATEO_BASE_TICKS = 20
COOLDOWN_PATEO_MIN_TICKS = 1

# Intensidades para acciones del script.
Z_BAJO = 15  # Fijo: pasar_a() utiliza esta intensidad.
Z_MEDIO = 50
Z_ALTO = 100

# Límite fijo de ejecución por script.
TIMEOUT_SCRIPT_S = 0.100

# Propuesta para las estadísticas PACSS
STAT_MIN = 0
STAT_MAX = 100
STATS_TOTAL = 300
