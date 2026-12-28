"""What each role may do.

Routes ask for a permission, not for a role. A new role therefore only needs an entry here.
"""

from enum import StrEnum


class Role(StrEnum):
    VIEWER = "viewer"
    ENGINEER = "engineer"
    ADMIN = "admin"


class Permission(StrEnum):
    # Read documents and the graph, search, and ask questions.
    READ = "read"
    # Upload and delete documents, and rebuild their graph.
    MANAGE_DOCUMENTS = "manage_documents"
    # Approve maintenance tasks that an agent proposes.
    CREATE_TASKS = "create_tasks"
    MANAGE_USERS = "manage_users"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.VIEWER: frozenset({Permission.READ}),
    Role.ENGINEER: frozenset(
        {Permission.READ, Permission.MANAGE_DOCUMENTS, Permission.CREATE_TASKS}
    ),
    Role.ADMIN: frozenset(Permission),
}
