"""
URL configuration for Portfolio Builder Django project.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import RedirectView

urlpatterns = [
    # Admin
    path('admin/', admin.site.urls),
    
    # Main application URLs
    path('', include('apps.core.urls')),
    path('portfolios/', include('apps.portfolios.urls')),
    path('analytics/', include('apps.analytics.urls')),
    path('publishing/', include('apps.publishing.urls')),
    
    # API URLs
    path('api/v1/', include('apps.portfolios.api.urls')),
    path('api/v1/analytics/', include('apps.analytics.api.urls')),
    path('api/v1/publishing/', include('apps.publishing.api.urls')),
    
    # Health check
    path('health/', include('apps.core.health_urls')),
    
    # Favicon redirect
    path('favicon.ico', RedirectView.as_view(url='/static/favicon.ico', permanent=True)),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
    
    # Debug toolbar
    if 'debug_toolbar' in settings.INSTALLED_APPS:
        import debug_toolbar
        urlpatterns = [
            path('__debug__/', include(debug_toolbar.urls)),
        ] + urlpatterns

# Custom error handlers
handler404 = 'apps.core.views.handler404'
handler500 = 'apps.core.views.handler500'