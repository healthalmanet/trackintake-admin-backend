from django.urls import path
from .views import (
    SubscriptionPlanAPI,
    UpdateSubscriptionPlanAPI,
    SubscriptionUsageAPI,
    PaymentAnalyticsAPI,
    PlanDurationTrackingAPI,
    AdminAssignUserPlanAPI,
    get_subscription_plan,
    CreatePaymentAPI,
)
from .utils import get_user_plan_and_upgrade

urlpatterns = [
    path("plans/", SubscriptionPlanAPI.as_view()),
    path("plans/update/<int:pk>/", UpdateSubscriptionPlanAPI.as_view()),
    path("assign-plan/", AdminAssignUserPlanAPI.as_view()),
    path("usage/", SubscriptionUsageAPI.as_view()),
    path("payments/analytics/", PaymentAnalyticsAPI.as_view()),
    path("payments/create/", CreatePaymentAPI.as_view()),
    path("plans/duration/", PlanDurationTrackingAPI.as_view()),
    path("api/subscription/", get_subscription_plan)
]
