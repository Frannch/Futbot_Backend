from unittest.mock import MagicMock,patch
import pytest
from fastapi.testclient import TestClient
from app.models import Club, Ligas, User  # Ajustá los imports según tu proyecto
from app.main import app
from app.database import get_db
from app.auth.jwt import get_user_jwt

Client = TestClient(app, raise_server_exceptions=False)

# 1. Fixture para el Usuario autenticado
@pytest.fixture
def user_mock():
    # Podés usar MagicMock o instanciar el modelo si no requiere BD activa
    user = MagicMock(spec=User)
    user.id = 1
    user.email = "usuario_test@ejemplo.com"
    return user


# 2. Fixture para el Club del usuario
@pytest.fixture
def club_mock():
    club = MagicMock(spec=Club)
    club.id = 10
    club.id_propietario = 1
    club.name = "Club Test FC"
    return club


# 3. Fixtures para las Ligas y el formato tupla (liga, equipos_inscriptos)
@pytest.fixture
def ligas_factory():
    def _crear_ligas(cantidad=3):
        ligas = []
        for i in range(1, cantidad + 1):
            ligas.append(
                Ligas(
                    id=i,
                    name=f"Liga Test {i}",
                    tipo="publica" if i % 2 != 0 else "privada",
                    password_hash=None,
                    duracion_partido=90,
                    cantidad_equipos=10,
                    estado="espera",
                    id_club_creador=100 + i,
                )
            )
        return ligas

    return _crear_ligas


@pytest.fixture
def ligas_pendientes_db_mock(ligas_factory):
    """
    Retorna la lista de tuplas (liga, equipos_inscriptos)
    tal cual como lo espera el loop de tu endpoint.
    """
    lista = ligas_factory(cantidad=3)
    # Emparejamos cada liga con un número simulado de equipos inscriptos
    return [(liga, 4) for liga in lista]

def test_existoso(user_mock, club_mock, ligas_pendientes_db_mock):
    # 1. Overrides de FastAPI (Inyectan Mocks para Auth y BD)
    app.dependency_overrides[get_user_jwt] = lambda: user_mock
    app.dependency_overrides[get_db] = lambda: MagicMock()

    # 2. Bloque de Parches (Asegurarse de hacer la llamada adentro del 'with')
    with (
        patch("app.routers.liga.get_club_by_owner") as mock_get_club,
        patch("app.routers.liga.get_pending_leagues") as mock_get_leagues,
    ):
        mock_get_club.return_value = club_mock
        mock_get_leagues.return_value = ligas_pendientes_db_mock

        # 3. Petición HTTP al endpoint (Adentro del 'with')
        response = Client.get("/api/ligas")

        # 4. Aserciones
        assert response.status_code == 200
        data = response.json()
        
        # Verificamos la clave que exige tu esquema ListaLigaResponse
        assert "lista_liga" in data
        assert len(data["lista_liga"]) == len(ligas_pendientes_db_mock)

        ligas_respuesta = data["lista_liga"]
        for i, (liga_mock, equipos_inscriptos) in enumerate(ligas_pendientes_db_mock):
            item_json = ligas_respuesta[i]

            assert item_json["id"] == liga_mock.id
            assert item_json["name"] == liga_mock.name
            assert item_json["duracion_partido"] == liga_mock.duracion_partido
            assert item_json["maxima_cantidad_clubes"] == liga_mock.cantidad_equipos
            assert item_json["cantidad_de_equipos_insc"] == equipos_inscriptos
            assert item_json["tipo"] == liga_mock.tipo

    # 5. Limpieza obligatoria de overrides
    app.dependency_overrides.clear()

def test_no_tener_club(user_mock):
    app.dependency_overrides[get_user_jwt] = lambda: user_mock
    app.dependency_overrides[get_db] = lambda: MagicMock()

    with (
        patch("app.routers.liga.get_club_by_owner") as mock_get_club,
    ):
        mock_get_club.return_value = None

        response = Client.get("/api/ligas")

        assert response.status_code == 404
        assert response.json()["detail"] == "El usuario autenticado no posee un club registrado."

def test_error_inesperado_500(user_mock, club_mock):
    app.dependency_overrides[get_user_jwt] = lambda: user_mock
    app.dependency_overrides[get_db] = lambda: MagicMock()

    with (
        patch("app.routers.liga.get_club_by_owner") as mock_get_club,
        patch("app.routers.liga.get_pending_leagues") as mock_get_leagues,
    ):
        mock_get_club.return_value = club_mock
        
        mock_get_leagues.side_effect = Exception("Error critico de base de datos")

        response = Client.get("/api/ligas")

        assert response.status_code == 500
        assert "Internal Server Error" in response.text

    app.dependency_overrides.clear()