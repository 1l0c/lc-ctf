"""The GraphQL schema: root Query and Mutation (platform/schema.graphql)."""

import graphene

from ctf.graphql import mutations as m
from ctf.graphql.permissions import allow, ctx, public, staff_only
from ctf.graphql.types import ControlType, EventType, LabType, LeaderboardType, Viewer


class Query(graphene.ObjectType):
    """Root queries. Every resolver is marked ``public`` or ``staff_only``."""

    class Meta:
        default_resolver = allow()

    viewer = graphene.Field(Viewer, required=True)
    event = graphene.Field(EventType, required=True)
    labs = graphene.List(
        graphene.NonNull(LabType),
        required=True,
        description="Enabled labs, ordered by number. Empty for teams until the event has started.",
    )
    lab = graphene.Field(LabType, slug=graphene.String(required=True))
    leaderboard = graphene.Field(LeaderboardType, required=True)
    control = graphene.Field(ControlType, description="Staff only; null otherwise.")

    @staticmethod
    @public
    def resolve_viewer(root, info):
        return ctx(info)

    @staticmethod
    @public
    def resolve_event(root, info):
        return ctx(info).event

    @staticmethod
    @public
    def resolve_labs(root, info):
        return ctx(info).visible_labs()

    @staticmethod
    @public
    def resolve_lab(root, info, slug: str):
        return ctx(info).visible_lab(slug)

    @staticmethod
    @public
    def resolve_leaderboard(root, info):
        return ctx(info).leaderboard

    @staticmethod
    @staff_only
    def resolve_control(root, info):
        return ctx(info)


class Mutation(graphene.ObjectType):
    """Root mutations. Every one subclasses ``CtfMutation`` with a declared permission."""

    class Meta:
        default_resolver = allow()

    create_team = m.CreateTeam.Field(required=True)
    join_team = m.JoinTeam.Field(required=True)
    leave_team = m.LeaveTeam.Field(required=True)

    submit_answer = m.SubmitAnswer.Field(required=True)
    submit_fix = m.SubmitFix.Field(required=True, description="optionId is a FixOption id.")
    take_hint = m.TakeHint.Field(required=True)
    take_task_hint = m.TakeTaskHint.Field(required=True)
    open_solution = m.OpenSolution.Field(
        required=True, description="The team sees the solution and earns no more points on the lab. Cannot be undone."
    )

    start_instance = m.StartInstance.Field(required=True)
    extend_instance = m.ExtendInstance.Field(required=True)
    restart_instance = m.RestartInstance.Field(required=True)
    stop_instance = m.StopInstance.Field(required=True)

    event_action = m.EventActionMutation.Field(required=True)
    set_lab_enabled = m.SetLabEnabled.Field(required=True)
    apply_lab_preset = m.ApplyLabPreset.Field(required=True, description="preset: all | none")
    set_solution_revealed = m.SetSolutionRevealed.Field(required=True)
    set_solutions_on_demand = m.SetSolutionsOnDemand.Field(required=True)
    set_default_lifetime = m.SetDefaultLifetime.Field(required=True)
    set_max_instances = m.SetMaxInstances.Field(required=True)
    set_leaderboard_freeze = m.SetLeaderboardFreeze.Field(
        required=True, description="percent: 1 to 99 of the session time, or null to never freeze."
    )
    delete_team = m.DeleteTeam.Field(required=True)
    accept_answer = m.AcceptAnswer.Field(
        required=True, description="Adds the answer to the task's accepted answers and regrades earlier attempts."
    )
    stop_team_instance = m.StopTeamInstance.Field(required=True)


schema = graphene.Schema(query=Query, mutation=Mutation, auto_camelcase=True)
