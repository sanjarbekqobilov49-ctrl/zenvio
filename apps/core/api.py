from django.db.models import Count
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import can_operate


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"status": "ok", "service": "zenvio", "version": "1.0"})


class ConversationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    contact = serializers.CharField(source="contact.name", allow_null=True)
    channel = serializers.CharField(source="channel.name")
    status = serializers.CharField()
    ai_mode = serializers.CharField()
    unread_count = serializers.IntegerField()
    last_message_at = serializers.DateTimeField()


class MeView(APIView):
    def get(self, request):
        from apps.workspaces.models import WorkspaceMembership

        memberships = (
            WorkspaceMembership.objects.filter(
                user=request.user, is_active=True, workspace__is_active=True
            )
            .select_related("workspace")
        )
        return Response(
            {
                "id": request.user.pk,
                "email": request.user.email,
                "full_name": request.user.full_name,
                "is_staff": request.user.is_staff,
                "workspaces": [
                    {
                        "id": str(m.workspace_id),
                        "name": m.workspace.name,
                        "slug": m.workspace.slug,
                        "role": m.role,
                        "active": bool(
                            request.workspace and request.workspace.pk == m.workspace_id
                        ),
                    }
                    for m in memberships
                ],
            }
        )


class ConversationListView(APIView):
    def get(self, request):
        from apps.inbox.models import Conversation

        if request.workspace is None:
            return Response(
                {"detail": "Faol workspace tanlanmagan."}, status=status.HTTP_400_BAD_REQUEST
            )
        qs = Conversation.objects.filter(workspace=request.workspace).select_related(
            "contact", "channel"
        )
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        search = request.query_params.get("q")
        if search:
            qs = qs.filter(contact__name__icontains=search)
        data = ConversationSerializer(qs.order_by("-last_message_at")[:50], many=True).data
        return Response({"results": data})


class MessageSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    direction = serializers.CharField()
    author_type = serializers.CharField()
    body = serializers.CharField()
    status = serializers.CharField()
    created_at = serializers.DateTimeField()


class ConversationDetailView(APIView):
    def get(self, request, conversation_id):
        from apps.inbox.models import Conversation, Message

        if request.workspace is None:
            return Response({"detail": "Workspace yo'q."}, status=400)
        try:
            conversation = Conversation.objects.get(
                pk=conversation_id, workspace=request.workspace
            )
        except Conversation.DoesNotExist:
            return Response({"detail": "Topilmadi."}, status=404)
        messages = conversation.messages.order_by("created_at")
        return Response(
            {
                "id": str(conversation.pk),
                "status": conversation.status,
                "ai_mode": conversation.ai_mode,
                "messages": MessageSerializer(messages, many=True).data,
            }
        )


class SendMessageView(APIView):
    def post(self, request, conversation_id):
        from apps.inbox.models import Conversation
        from apps.inbox.services import send_operator_message

        if not can_operate(request.membership):
            return Response({"detail": "Ruxsat yo'q."}, status=403)
        try:
            conversation = Conversation.objects.get(
                pk=conversation_id, workspace=request.workspace
            )
        except Conversation.DoesNotExist:
            return Response({"detail": "Topilmadi."}, status=404)
        body = (request.data.get("body") or "").strip()
        if not body:
            return Response({"detail": "Xabar bo'sh."}, status=400)
        message = send_operator_message(conversation, request.user, body)
        return Response(MessageSerializer(message).data, status=201)
