from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.urls import re_path
from django.http import FileResponse

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('core.urls')), 
]

if not settings.DEBUG and (settings.BASE_DIR / 'dist').is_dir():
    def frontend(request):
        return FileResponse((settings.BASE_DIR / 'dist/index.html').open('rb'), content_type='text/html')

    urlpatterns.append(re_path(r'^(?!(?:api|admin|static|assets)(?:/|$)).*$', frontend))
