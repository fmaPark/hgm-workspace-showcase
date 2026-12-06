from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.models import Base, Permission, PermissionSet, Role, User
from core.services.permission_resolution import diff_permissions, effective_permission_names


def test_effective_permissions_are_direct_and_permission_set_union():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    direct = Permission(name="direct", area="테스트")
    inherited = Permission(name="inherited", area="테스트")
    permission_set = PermissionSet(name="set", description="set", permissions=[inherited])
    role = Role(name="role", permissions=[direct], permission_sets=[permission_set])
    user = User(username="user", roles=[role])
    session.add(user)
    session.commit()

    assert effective_permission_names(session, user.id) == {"direct", "inherited"}
    assert diff_permissions({"a", "b"}, {"b", "c"}) == (["c"], ["a"])

    session.close()
