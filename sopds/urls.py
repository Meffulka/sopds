"""sopds URL Configuration."""
from django.contrib import admin
from django.urls import include, path, reverse_lazy
from django.views.generic import RedirectView

urlpatterns = [
    path('opds/', include('opds_catalog.urls', namespace='opds')),
    path('web/', include('sopds_web_backend.urls', namespace='web')),
    path('admin/', admin.site.urls),
    path('', RedirectView.as_view(url=reverse_lazy("web:main"))),
]
