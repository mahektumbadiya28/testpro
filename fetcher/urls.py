'''from django.urls import path
from .views import fetch_data, EventListView

urlpatterns = [
    path('fetch/', fetch_data),
    path('events/', EventListView.as_view()),
]

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import EventViewSet


router = DefaultRouter()
router.register(r'events', EventViewSet, basename='event')

urlpatterns = [
    path('', include(router.urls)),
]
'''
# fetcher/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import EventViewSet, scrape_events

router = DefaultRouter()
router.register(r'events', EventViewSet, basename='event')
router.register(r'hackathons', EventViewSet, basename='hackathon')

urlpatterns = [
    # Custom pipeline endpoint:
    # POST /api/events/scrape/
    path('events/scrape/', scrape_events, name='events-scrape'),

    # Standard CRUD routes: /api/events/, /api/events/<id>/
    path('', include(router.urls)),
]
