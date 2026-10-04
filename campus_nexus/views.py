from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.parsers import MultiPartParser, FormParser
from campus_nexus.payment_permissions import CanManagePayments, payment_management_association

from campus_nexus.models import (
    Faculty, Course, Association, Member,
    Cabinet, Payment, Event, Membership, Fee, Feedback
)
from campus_nexus.serializers import ( CabinetMemberSerializer,
    FacultySerializer, CourseSerializer, AssociationSerializer, MemberSerializer,
    CabinetSerializer, PaymentSerializer, EventSerializer, MembershipSerializer, FeeSerializer, FeedbackSerializer
)

import hmac
import hashlib
import subprocess
import os
from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt

@csrf_exempt
def github_deploy(request):
    if request.method != "POST":
        return HttpResponseForbidden("Only POST allowed")

    if not getattr(settings, "GITHUB_DEPLOY_WEBHOOK_ENABLED", False):
        return HttpResponseForbidden("Deployment webhook disabled")

    webhook_secret = getattr(settings, "GITHUB_DEPLOY_WEBHOOK_SECRET", "")
    deploy_script = getattr(settings, "GITHUB_DEPLOY_SCRIPT", "")
    if not webhook_secret or not deploy_script:
        return HttpResponseForbidden("Deployment webhook not configured")

    # Verify GitHub signature
    header_signature = request.headers.get("X-Hub-Signature-256")
    if not header_signature:
        return HttpResponseForbidden("Missing signature")

    try:
        sha_name, signature = header_signature.split("=", 1)
    except ValueError:
        return HttpResponseForbidden("Invalid signature format")

    if sha_name != "sha256":
        return HttpResponseForbidden("Invalid signature format")

    mac = hmac.new(webhook_secret.encode("utf-8"), msg=request.body, digestmod=hashlib.sha256)
    if not hmac.compare_digest(mac.hexdigest(), signature):
        return HttpResponseForbidden("Invalid signature")

    # Run deploy script asynchronously
    script_path = os.path.abspath(os.path.expanduser(deploy_script))
    subprocess.Popen(["/bin/bash", script_path], cwd=os.path.dirname(script_path) or None)

    return HttpResponse("Deployment started", status=202)


# Base view with JWT + IsAuthenticated
class BaseAuthenticatedView:
    authentication_classes = (JWTAuthentication,)
    permission_classes = (IsAuthenticated,)


# Faculty
class FacultyListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Faculty.objects.all()
    serializer_class = FacultySerializer


class FacultyDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Faculty.objects.all()
    serializer_class = FacultySerializer


# Course
class CourseListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Course.objects.all()
    serializer_class = CourseSerializer


class CourseDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Course.objects.all()
    serializer_class = CourseSerializer


# Association
class AssociationListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Association.objects.all()
    serializer_class = AssociationSerializer
    parser_classes = (MultiPartParser, FormParser)  # handle logo upload


class AssociationDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Association.objects.all()
    serializer_class = AssociationSerializer
    parser_classes = (MultiPartParser, FormParser)


# Member
class MemberListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Member.objects.all()
    serializer_class = MemberSerializer


class MemberDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Member.objects.all()
    serializer_class = MemberSerializer


# -Cabinet
class CabinetListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Cabinet.objects.all()
    serializer_class = CabinetSerializer


class CabinetDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Cabinet.objects.all()
    serializer_class = CabinetSerializer

# -Cabinet Member
class CabinetMemberListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Cabinet.objects.all()
    serializer_class = CabinetMemberSerializer

class CabinetMemberDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Cabinet.objects.all()
    serializer_class = CabinetMemberSerializer

#  Payment
class PaymentManagementMixin(BaseAuthenticatedView):
    permission_classes = (CanManagePayments,)

    def get_queryset(self):
        queryset = Payment.objects.select_related("membership", "charge", "fee")
        association_id = payment_management_association(self.request.user)
        if association_id is not None:
            queryset = queryset.filter(membership__association_id=association_id)
        return queryset

    def perform_create(self, serializer):
        serializer.save(recorded_by=self.request.user)


class PaymentListView(PaymentManagementMixin, generics.ListCreateAPIView):
    serializer_class = PaymentSerializer
    parser_classes = (MultiPartParser, FormParser)  # handle receipt upload


class PaymentDetailView(PaymentManagementMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PaymentSerializer
    parser_classes = (MultiPartParser, FormParser)


# Event
class EventListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Event.objects.all()
    serializer_class = EventSerializer


class EventDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Event.objects.all()
    serializer_class = EventSerializer


# Membership
class MembershipListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Membership.objects.all()
    serializer_class = MembershipSerializer


class MembershipDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Membership.objects.all()
    serializer_class = MembershipSerializer


# Fee
class FeeListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Fee.objects.all()
    serializer_class = FeeSerializer


class FeeDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Fee.objects.all()
    serializer_class = FeeSerializer


#Feedback
class FeedbackListView(BaseAuthenticatedView, generics.ListCreateAPIView):
    queryset = Feedback.objects.all()
    serializer_class = FeedbackSerializer

class FeedbackDetailView(BaseAuthenticatedView, generics.RetrieveUpdateDestroyAPIView):
    queryset = Feedback.objects.all()
    serializer_class = FeedbackSerializer
