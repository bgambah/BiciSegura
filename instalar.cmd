@echo off
setlocal
cd /d "%~dp0"
docker compose version >nul 2>&1 || goto docker
docker info >nul 2>&1 || goto docker
set "compose=docker compose -f docker-compose.yml -f docker-compose.full.yml"
%compose% up --build --wait --wait-timeout 240 || goto error
%compose% exec -T api python manage.py load_bikeways --bogota --if-empty || echo AVISO: No se pudo importar la red. Vuelve a ejecutar instalar.cmd para reintentar.
echo BiciSegura disponible en http://localhost:5173
start "" "http://localhost:5173"
exit /b 0
:docker
echo Instala o inicia Docker Desktop con contenedores Linux y Compose v2.
echo https://www.docker.com/products/docker-desktop/
exit /b 1
:error
%compose% ps
echo Revisa Docker, la conexion y los puertos 5173 y 5433.
exit /b 1
