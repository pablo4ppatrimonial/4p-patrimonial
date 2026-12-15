import pytest

from sdr_api.orgs.permissions import (
    PermissionDenied,
    check_invite,
    check_removal,
    check_role_change,
)


@pytest.mark.parametrize("actor", ["owner", "admin"])
def test_owner_e_admin_convidam(actor: str) -> None:
    check_invite(actor, "seller")
    check_invite(actor, "admin")


@pytest.mark.parametrize("actor", ["manager", "seller", "viewer"])
def test_demais_papeis_nao_convidam(actor: str) -> None:
    with pytest.raises(PermissionDenied):
        check_invite(actor, "viewer")


def test_ninguem_convida_como_owner() -> None:
    with pytest.raises(PermissionDenied):
        check_invite("owner", "owner")


def test_admin_muda_papel_de_quem_nao_e_owner() -> None:
    check_role_change("admin", "seller", "manager")


@pytest.mark.parametrize(("target", "new"), [("owner", "admin"), ("admin", "owner")])
def test_admin_nao_mexe_com_owner(target: str, new: str) -> None:
    with pytest.raises(PermissionDenied):
        check_role_change("admin", target, new)


def test_owner_promove_a_owner() -> None:
    check_role_change("owner", "admin", "owner")


def test_manager_nao_muda_papeis() -> None:
    with pytest.raises(PermissionDenied):
        check_role_change("manager", "seller", "viewer")


def test_qualquer_um_pode_sair() -> None:
    check_removal(actor_role="viewer", is_self=True, target_role="viewer")


def test_seller_nao_remove_outros() -> None:
    with pytest.raises(PermissionDenied):
        check_removal(actor_role="seller", is_self=False, target_role="viewer")


def test_admin_nao_remove_owner() -> None:
    with pytest.raises(PermissionDenied):
        check_removal(actor_role="admin", is_self=False, target_role="owner")


def test_owner_remove_owner() -> None:
    check_removal(actor_role="owner", is_self=False, target_role="owner")
