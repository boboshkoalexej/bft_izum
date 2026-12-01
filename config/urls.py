from django.urls import path
from django.contrib.auth import views as auth_views
from portal import views, analytics

urlpatterns = [
    path('statistics/',analytics.statistics,name='statistics'),
    path('deadlines/',analytics.deadlines,name='deadlines'),
    path('reports/plan-fact/',analytics.plan_fact,name='plan_fact'),
    path('notifications/',analytics.notifications,name='notifications'),
    path('notifications/<int:pk>/read/',analytics.read_notice,name='read_notice'),
    path('', views.dashboard, name='dashboard'),
    path('login/', auth_views.LoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('health/', views.health, name='health'),
    path('requests/new/', views.request_create, name='request_create'),
    path('requests/<int:pk>/', views.request_detail, name='request_detail'),
    path('requests/<int:pk>/items/<int:item_id>/review/', views.item_review, name='item_review'),
    path('requests/<int:pk>/items/<int:item_id>/execution/', views.item_execution, name='item_execution'),
]
