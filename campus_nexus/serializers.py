from rest_framework import serializers
from campus_nexus.models import (
    Faculty, Course, Association, Member, Cabinet, CabinetMember,
    Payment, Event, Fee, Membership, Feedback
)


class FacultySerializer(serializers.ModelSerializer):
    class Meta:
        model = Faculty
        fields = '__all__'


class CourseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Course
        fields = '__all__'


class AssociationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Association
        fields = '__all__'


class MemberSerializer(serializers.ModelSerializer):
    full_name = serializers.ReadOnlyField()

    class Meta:
        model = Member
        fields = '__all__'


class CabinetSerializer(serializers.ModelSerializer):
    association_name = serializers.CharField(source="association.name", read_only=True)

    class Meta:
        model = Cabinet
        fields = '__all__'

class CabinetMemberSerializer(serializers.ModelSerializer):
    member_name = serializers.CharField(source="member.full_name", read_only=True)

    class Meta:
        model = CabinetMember
        fields = '__all__'


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = '__all__'
        read_only_fields = ('recorded_by', 'recorded_at')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        # Restrict writable relations as well as the payment queryset itself.
        # No request context must never grant an unrestricted write scope.
        for name in ('membership', 'charge', 'fee'):
            queryset = self.fields[name].queryset
            if request is None or not request.user.is_authenticated:
                queryset = queryset.none()
            elif not request.user.is_superuser:
                assoc_admin = getattr(request.user, 'association_admin', None)
                queryset = (
                    queryset.filter(association_id=assoc_admin.association_id)
                    if assoc_admin else queryset.none()
                )
            self.fields[name].queryset = queryset

    def validate(self, attrs):
        from copy import copy
        from django.core.exceptions import ValidationError

        candidate = copy(self.instance) if self.instance is not None else Payment()
        for name, value in attrs.items():
            setattr(candidate, name, value)
        if candidate.fee_id and candidate.membership_id:
            if candidate.fee.association_id != candidate.membership.association_id:
                raise serializers.ValidationError({'fee': 'Fee must belong to the membership association.'})
        try:
            candidate.full_clean()
        except ValidationError as exc:
            raise serializers.ValidationError(exc.message_dict)
        return attrs


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = '__all__'


class FeeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Fee
        fields = '__all__'


class MembershipSerializer(serializers.ModelSerializer):
    class Meta:
        model = Membership
        fields = '__all__'


class FeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feedback
        fields = '__all__'
