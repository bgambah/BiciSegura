from django.urls import path, include
from django.http import JsonResponse
from rest_framework.routers import DefaultRouter
from .account_views import LoginView, LogoutView, PasswordResetConfirmView, PasswordResetRequestView, SessionRefreshView
from .moderation import AdminStatsView, ManagedUserViewSet, ModerationViewSet
from .views import (
    AddressSuggestionsView, MeExportView, PrivacyPolicyView,
    RegisterUserView, MeView, IncidentReportViewSet, TripViewSet,
    RouteSearchView, RouteCapabilitiesView, RouteHistoryView, RouteChoicesView, RouteFavoritesView, RouteDetailView, UnsafeZonesView, BikewayListView,
)

router = DefaultRouter()

router.register(r'reports', IncidentReportViewSet, basename='report')
router.register(r'trips', TripViewSet, basename='trip')
router.register(r'management/reports', ModerationViewSet, basename='moderation-report')
router.register(r'management/users', ManagedUserViewSet, basename='managed-user')

urlpatterns = [
    path('health/', lambda request: JsonResponse({'ready': True}), name='health'),
    
    path('auth/register/', RegisterUserView.as_view(), name='register'),
    path('auth/login/', LoginView.as_view(), name='login'),
    path('auth/refresh/', SessionRefreshView.as_view(), name='token_refresh'),
    path('auth/logout/', LogoutView.as_view(), name='logout'),
    path('auth/me/', MeView.as_view(), name='me'),
    path('auth/me/export/', MeExportView.as_view(), name='me_export'),
    path('privacy/', PrivacyPolicyView.as_view(), name='privacy'),
    path('auth/password/reset/', PasswordResetRequestView.as_view(), name='password_reset'),
    path('auth/password/reset/confirm/', PasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('addresses/suggest/', AddressSuggestionsView.as_view(), name='address_suggestions'),
    path('management/stats/', AdminStatsView.as_view(), name='admin_stats'),

    
    path('routes/capabilities/', RouteCapabilitiesView.as_view(), name='route_capabilities'),
    path('routes/favorites/', RouteFavoritesView.as_view(), name='route_favorites'),
    path('routes/choices/', RouteChoicesView.as_view(), name='route_choices'),
    path('routes/history/', RouteHistoryView.as_view(), name='route_history'),
    path('routes/search/', RouteSearchView.as_view(), name='route_search'),
    path('routes/<int:pk>/', RouteDetailView.as_view(), name='route_detail'),
    path('zones/unsafe/', UnsafeZonesView.as_view(), name='unsafe_zones'),
    path('bikeways/', BikewayListView.as_view(), name='bikeways'),

    
    path('', include(router.urls)),
]
