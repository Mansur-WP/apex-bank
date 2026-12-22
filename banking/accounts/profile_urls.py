from django.urls import path
from .views import ChangePasswordView, ProfileView, SetTransferPinView

urlpatterns = [
    path("",          ProfileView.as_view(),         name="profile"),
    path("password/", ChangePasswordView.as_view(),  name="change_password"),
    path("transfer-pin/", SetTransferPinView.as_view(), name="set_transfer_pin"),
]
