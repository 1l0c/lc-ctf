import graphene

from .models import Vault


class AccountType(graphene.ObjectType):
    username = graphene.String(required=True)
    pin_length = graphene.Int(required=True, description="Number of digits in the PIN.")


class Query(graphene.ObjectType):
    account = graphene.Field(AccountType, required=True, description="The PIN-protected account.")

    def resolve_account(self, info):
        vault = Vault.objects.get()
        return AccountType(username=vault.username, pin_length=len(vault.pin))


class Login(graphene.Mutation):
    class Arguments:
        pin = graphene.String(required=True)

    ok = graphene.Boolean(required=True)
    flag = graphene.String(description="The account secret, returned only on the correct PIN.")

    def mutate(self, info, pin):
        vault = Vault.objects.get()
        if pin == vault.pin:  # a short numeric PIN, compared directly
            return Login(ok=True, flag=vault.flag)
        return Login(ok=False, flag=None)


class Mutation(graphene.ObjectType):
    login = Login.Field(description="Sign in with the account PIN.")


schema = graphene.Schema(query=Query, mutation=Mutation)
