from django.urls import path
from django.contrib.auth import views as auth_views
from portal import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('login/', auth_views.LoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('health/', views.health, name='health'),
    path('requests/new/', views.request_create, name='request_create'),
    path('requests/<int:pk>/', views.request_detail, name='request_detail'),
    path('requests/<int:pk>/items/<int:item_id>/review/', views.item_review, name='item_review'),
    path('requests/<int:pk>/items/<int:item_id>/execution/', views.item_execution, name='item_execution'),
]
