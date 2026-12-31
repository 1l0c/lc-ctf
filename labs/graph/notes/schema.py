import graphene
from django.contrib.auth.models import User
from graphene_django import DjangoObjectType

from .models import Note


class UserType(DjangoObjectType):
    class Meta:
        model = User
        fields = "__all__"


class NoteType(DjangoObjectType):
    class Meta:
        model = Note
        fields = "__all__"


class Query(graphene.ObjectType):
    public_notes = graphene.List(
        graphene.NonNull(NoteType),
        required=True,
        description="Notes their owners have shared with everyone, newest first.",
    )
    note = graphene.Field(
        NoteType,
        id=graphene.ID(required=True),
        description="A single public note.",
    )

    def resolve_public_notes(self, info):
        return Note.objects.filter(is_private=False).select_related("owner")

    def resolve_note(self, info, id):
        return Note.objects.filter(is_private=False, pk=id).first()


schema = graphene.Schema(query=Query)
