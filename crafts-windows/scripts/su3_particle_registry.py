#!/usr/bin/env python
"""Exact, answer-free SU(3) particle-component registries.

The tables in this module are a machine-readable transcription of
``references/particle-tensors.md``.  They contain only representation
conventions and physical component names; they do not contain decay channels,
amplitudes, expected ranks, or literature-derived answers.

Exact scalar expressions use a closed recursive AST with operations
``rat``, ``sqrt``, ``neg``, ``mul``, and ``add``.  Floating-point numbers are
rejected at every level so downstream flavor projections never silently lose
normalization information.
"""

from __future__ import annotations

import copy
from fractions import Fraction
from hashlib import sha256
from math import isqrt
import json
import re
from typing import Dict, List, Mapping, MutableMapping, Sequence, Tuple


EXACT_AST_OPS = frozenset({"rat", "sqrt", "neg", "mul", "add"})
REGISTRY_ENTRY_SCHEMA = "su3-particle-component-registry-entry"
REGISTRY_BUNDLE_SCHEMA = "su3-particle-component-registry-bundle"
COMPONENT_IDENTITY_SCHEMA = "su3-particle-component-identity"
EXTERNAL_STATE_TRANSFORM_SCHEMA = "su3-physical-external-state-transform"


def _identity(
    component_id: str,
    *,
    charge: int,
    baryon_number: int,
    strangeness: int,
    charm: int = 0,
    bottomness: int = 0,
    net_flavor: Tuple[int, int, int, int, int],
    conjugate_component_id: str | None,
    particle_assignment: str,
) -> Dict[str, object]:
    """Return one exact, display-independent physical component identity."""

    u, d, s, c, b = map(int, net_flavor)
    if (2 * u - d - s + 2 * c - b) % 3:
        raise ValueError(f"{component_id} has nonintegral electric charge")
    derived_charge = (2 * u - d - s + 2 * c - b) // 3
    if (u + d + s + c + b) % 3:
        raise ValueError(f"{component_id} has nonintegral baryon number")
    derived_baryon_number = (u + d + s + c + b) // 3
    if (
        derived_charge != charge
        or derived_baryon_number != baryon_number
        or -s != strangeness
        or c != charm
        or -b != bottomness
    ):
        raise ValueError(f"{component_id} identity metadata is inconsistent")
    if particle_assignment not in {"particle", "antiparticle", "self_conjugate"}:
        raise ValueError(f"{component_id} has an unsupported particle assignment")
    return {
        "schema": COMPONENT_IDENTITY_SCHEMA,
        "canonical_component_id": f"component:{component_id}",
        "component_id": component_id,
        "conjugate_component_id": conjugate_component_id,
        "particle_assignment": particle_assignment,
        "charge": charge,
        "baryon_number": baryon_number,
        "strangeness": strangeness,
        "charm": charm,
        "bottomness": bottomness,
        "net_flavor": {"u": u, "d": d, "s": s, "c": c, "b": b},
    }


_COMPONENT_IDENTITIES: Dict[str, Dict[str, object]] = {
    # Charmed antitriplet baryons.
    "Xi_c_zero": _identity("Xi_c_zero", charge=0, baryon_number=1, strangeness=-1, charm=1, net_flavor=(0, 1, 1, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    "Xi_c_plus": _identity("Xi_c_plus", charge=1, baryon_number=1, strangeness=-1, charm=1, net_flavor=(1, 0, 1, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    "Lambda_c_plus": _identity("Lambda_c_plus", charge=1, baryon_number=1, strangeness=0, charm=1, net_flavor=(1, 1, 0, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    # Light octet baryons.
    "Lambda": _identity("Lambda", charge=0, baryon_number=1, strangeness=-1, net_flavor=(1, 1, 1, 0, 0), conjugate_component_id="anti_Lambda", particle_assignment="particle"),
    "Sigma_zero": _identity("Sigma_zero", charge=0, baryon_number=1, strangeness=-1, net_flavor=(1, 1, 1, 0, 0), conjugate_component_id="anti_Sigma_zero", particle_assignment="particle"),
    "Sigma_plus": _identity("Sigma_plus", charge=1, baryon_number=1, strangeness=-1, net_flavor=(2, 0, 1, 0, 0), conjugate_component_id="anti_Sigma_minus", particle_assignment="particle"),
    "proton": _identity("proton", charge=1, baryon_number=1, strangeness=0, net_flavor=(2, 1, 0, 0, 0), conjugate_component_id="anti_proton", particle_assignment="particle"),
    "Sigma_minus": _identity("Sigma_minus", charge=-1, baryon_number=1, strangeness=-1, net_flavor=(0, 2, 1, 0, 0), conjugate_component_id="anti_Sigma_plus", particle_assignment="particle"),
    "neutron": _identity("neutron", charge=0, baryon_number=1, strangeness=0, net_flavor=(1, 2, 0, 0, 0), conjugate_component_id="anti_neutron", particle_assignment="particle"),
    "Xi_minus": _identity("Xi_minus", charge=-1, baryon_number=1, strangeness=-2, net_flavor=(0, 1, 2, 0, 0), conjugate_component_id="anti_Xi_plus", particle_assignment="particle"),
    "Xi_zero": _identity("Xi_zero", charge=0, baryon_number=1, strangeness=-2, net_flavor=(1, 0, 2, 0, 0), conjugate_component_id="anti_Xi_zero", particle_assignment="particle"),
    # Light decuplet baryons.
    "Delta_pp": _identity("Delta_pp", charge=2, baryon_number=1, strangeness=0, net_flavor=(3, 0, 0, 0, 0), conjugate_component_id="anti_Delta_mm", particle_assignment="particle"),
    "Delta_p": _identity("Delta_p", charge=1, baryon_number=1, strangeness=0, net_flavor=(2, 1, 0, 0, 0), conjugate_component_id="anti_Delta_minus", particle_assignment="particle"),
    "Delta_zero": _identity("Delta_zero", charge=0, baryon_number=1, strangeness=0, net_flavor=(1, 2, 0, 0, 0), conjugate_component_id="anti_Delta_zero", particle_assignment="particle"),
    "Delta_minus": _identity("Delta_minus", charge=-1, baryon_number=1, strangeness=0, net_flavor=(0, 3, 0, 0, 0), conjugate_component_id="anti_Delta_plus", particle_assignment="particle"),
    "Sigma_star_plus": _identity("Sigma_star_plus", charge=1, baryon_number=1, strangeness=-1, net_flavor=(2, 0, 1, 0, 0), conjugate_component_id="anti_Sigma_star_minus", particle_assignment="particle"),
    "Sigma_star_zero": _identity("Sigma_star_zero", charge=0, baryon_number=1, strangeness=-1, net_flavor=(1, 1, 1, 0, 0), conjugate_component_id="anti_Sigma_star_zero", particle_assignment="particle"),
    "Sigma_star_minus": _identity("Sigma_star_minus", charge=-1, baryon_number=1, strangeness=-1, net_flavor=(0, 2, 1, 0, 0), conjugate_component_id="anti_Sigma_star_plus", particle_assignment="particle"),
    "Xi_star_zero": _identity("Xi_star_zero", charge=0, baryon_number=1, strangeness=-2, net_flavor=(1, 0, 2, 0, 0), conjugate_component_id="anti_Xi_star_zero", particle_assignment="particle"),
    "Xi_star_minus": _identity("Xi_star_minus", charge=-1, baryon_number=1, strangeness=-2, net_flavor=(0, 1, 2, 0, 0), conjugate_component_id="anti_Xi_star_plus", particle_assignment="particle"),
    "Omega_minus": _identity("Omega_minus", charge=-1, baryon_number=1, strangeness=-3, net_flavor=(0, 0, 3, 0, 0), conjugate_component_id="anti_Omega_plus", particle_assignment="particle"),
    # Pseudoscalar and vector mesons.  Octet/nonet embeddings share identities.
    "pi_plus": _identity("pi_plus", charge=1, baryon_number=0, strangeness=0, net_flavor=(1, -1, 0, 0, 0), conjugate_component_id="pi_minus", particle_assignment="particle"),
    "pi_minus": _identity("pi_minus", charge=-1, baryon_number=0, strangeness=0, net_flavor=(-1, 1, 0, 0, 0), conjugate_component_id="pi_plus", particle_assignment="antiparticle"),
    "pi_zero": _identity("pi_zero", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="pi_zero", particle_assignment="self_conjugate"),
    "eta8": _identity("eta8", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="eta8", particle_assignment="self_conjugate"),
    "K_plus": _identity("K_plus", charge=1, baryon_number=0, strangeness=1, net_flavor=(1, 0, -1, 0, 0), conjugate_component_id="K_minus", particle_assignment="particle"),
    "K_zero": _identity("K_zero", charge=0, baryon_number=0, strangeness=1, net_flavor=(0, 1, -1, 0, 0), conjugate_component_id="Kbar_zero", particle_assignment="particle"),
    "K_minus": _identity("K_minus", charge=-1, baryon_number=0, strangeness=-1, net_flavor=(-1, 0, 1, 0, 0), conjugate_component_id="K_plus", particle_assignment="antiparticle"),
    "Kbar_zero": _identity("Kbar_zero", charge=0, baryon_number=0, strangeness=-1, net_flavor=(0, -1, 1, 0, 0), conjugate_component_id="K_zero", particle_assignment="antiparticle"),
    "P1": _identity("P1", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="P1", particle_assignment="self_conjugate"),
    "rho_plus": _identity("rho_plus", charge=1, baryon_number=0, strangeness=0, net_flavor=(1, -1, 0, 0, 0), conjugate_component_id="rho_minus", particle_assignment="particle"),
    "rho_minus": _identity("rho_minus", charge=-1, baryon_number=0, strangeness=0, net_flavor=(-1, 1, 0, 0, 0), conjugate_component_id="rho_plus", particle_assignment="antiparticle"),
    "rho_zero": _identity("rho_zero", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="rho_zero", particle_assignment="self_conjugate"),
    "omega8": _identity("omega8", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="omega8", particle_assignment="self_conjugate"),
    "Kstar_plus": _identity("Kstar_plus", charge=1, baryon_number=0, strangeness=1, net_flavor=(1, 0, -1, 0, 0), conjugate_component_id="Kstar_minus", particle_assignment="particle"),
    "Kstar_zero": _identity("Kstar_zero", charge=0, baryon_number=0, strangeness=1, net_flavor=(0, 1, -1, 0, 0), conjugate_component_id="Kstarbar_zero", particle_assignment="particle"),
    "Kstar_minus": _identity("Kstar_minus", charge=-1, baryon_number=0, strangeness=-1, net_flavor=(-1, 0, 1, 0, 0), conjugate_component_id="Kstar_plus", particle_assignment="antiparticle"),
    "Kstarbar_zero": _identity("Kstarbar_zero", charge=0, baryon_number=0, strangeness=-1, net_flavor=(0, -1, 1, 0, 0), conjugate_component_id="Kstar_zero", particle_assignment="antiparticle"),
    "V1": _identity("V1", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="V1", particle_assignment="self_conjugate"),
    # Light (f0(500), K0*(700), a0(980), f0(980)) and heavy (K0*(1430), a0(1450), f0(1370/1500/1710))
    # scalar nonets.  Both the q qbar and the [qq][qbar qbar] structure use these identities; the
    # isoscalar slots S_n = (11+22)/sqrt2 and S_3 = (33) mix into the physical f0 states per structure.
    "a0_980_plus": _identity("a0_980_plus", charge=1, baryon_number=0, strangeness=0, net_flavor=(1, -1, 0, 0, 0), conjugate_component_id="a0_980_minus", particle_assignment="particle"),
    "a0_980_minus": _identity("a0_980_minus", charge=-1, baryon_number=0, strangeness=0, net_flavor=(-1, 1, 0, 0, 0), conjugate_component_id="a0_980_plus", particle_assignment="antiparticle"),
    "a0_980_zero": _identity("a0_980_zero", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="a0_980_zero", particle_assignment="self_conjugate"),
    "K0star_700_plus": _identity("K0star_700_plus", charge=1, baryon_number=0, strangeness=1, net_flavor=(1, 0, -1, 0, 0), conjugate_component_id="K0star_700_minus", particle_assignment="particle"),
    "K0star_700_zero": _identity("K0star_700_zero", charge=0, baryon_number=0, strangeness=1, net_flavor=(0, 1, -1, 0, 0), conjugate_component_id="K0star_700bar_zero", particle_assignment="particle"),
    "K0star_700_minus": _identity("K0star_700_minus", charge=-1, baryon_number=0, strangeness=-1, net_flavor=(-1, 0, 1, 0, 0), conjugate_component_id="K0star_700_plus", particle_assignment="antiparticle"),
    "K0star_700bar_zero": _identity("K0star_700bar_zero", charge=0, baryon_number=0, strangeness=-1, net_flavor=(0, -1, 1, 0, 0), conjugate_component_id="K0star_700_zero", particle_assignment="antiparticle"),
    "S_n": _identity("S_n", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="S_n", particle_assignment="self_conjugate"),
    "S_3": _identity("S_3", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="S_3", particle_assignment="self_conjugate"),
    "a0_1450_plus": _identity("a0_1450_plus", charge=1, baryon_number=0, strangeness=0, net_flavor=(1, -1, 0, 0, 0), conjugate_component_id="a0_1450_minus", particle_assignment="particle"),
    "a0_1450_minus": _identity("a0_1450_minus", charge=-1, baryon_number=0, strangeness=0, net_flavor=(-1, 1, 0, 0, 0), conjugate_component_id="a0_1450_plus", particle_assignment="antiparticle"),
    "a0_1450_zero": _identity("a0_1450_zero", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="a0_1450_zero", particle_assignment="self_conjugate"),
    "K0star_1430_plus": _identity("K0star_1430_plus", charge=1, baryon_number=0, strangeness=1, net_flavor=(1, 0, -1, 0, 0), conjugate_component_id="K0star_1430_minus", particle_assignment="particle"),
    "K0star_1430_zero": _identity("K0star_1430_zero", charge=0, baryon_number=0, strangeness=1, net_flavor=(0, 1, -1, 0, 0), conjugate_component_id="K0star_1430bar_zero", particle_assignment="particle"),
    "K0star_1430_minus": _identity("K0star_1430_minus", charge=-1, baryon_number=0, strangeness=-1, net_flavor=(-1, 0, 1, 0, 0), conjugate_component_id="K0star_1430_plus", particle_assignment="antiparticle"),
    "K0star_1430bar_zero": _identity("K0star_1430bar_zero", charge=0, baryon_number=0, strangeness=-1, net_flavor=(0, -1, 1, 0, 0), conjugate_component_id="K0star_1430_zero", particle_assignment="antiparticle"),
    "Sh_n": _identity("Sh_n", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="Sh_n", particle_assignment="self_conjugate"),
    "Sh_3": _identity("Sh_3", charge=0, baryon_number=0, strangeness=0, net_flavor=(0, 0, 0, 0, 0), conjugate_component_id="Sh_3", particle_assignment="self_conjugate"),
    # Charmed sextet baryons (symmetric light pair).
    "Sigma_c_pp": _identity("Sigma_c_pp", charge=2, baryon_number=1, strangeness=0, charm=1, net_flavor=(2, 0, 0, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    "Sigma_c_plus": _identity("Sigma_c_plus", charge=1, baryon_number=1, strangeness=0, charm=1, net_flavor=(1, 1, 0, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    "Sigma_c_zero": _identity("Sigma_c_zero", charge=0, baryon_number=1, strangeness=0, charm=1, net_flavor=(0, 2, 0, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    "Xi_c_prime_plus": _identity("Xi_c_prime_plus", charge=1, baryon_number=1, strangeness=-1, charm=1, net_flavor=(1, 0, 1, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    "Xi_c_prime_zero": _identity("Xi_c_prime_zero", charge=0, baryon_number=1, strangeness=-1, charm=1, net_flavor=(0, 1, 1, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    "Omega_c_zero": _identity("Omega_c_zero", charge=0, baryon_number=1, strangeness=-2, charm=1, net_flavor=(0, 0, 2, 1, 0), conjugate_component_id=None, particle_assignment="particle"),
    # Bottom antitriplet baryons (antisymmetric light pair).
    "Xi_b_minus": _identity("Xi_b_minus", charge=-1, baryon_number=1, strangeness=-1, bottomness=-1, net_flavor=(0, 1, 1, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    "Xi_b_zero": _identity("Xi_b_zero", charge=0, baryon_number=1, strangeness=-1, bottomness=-1, net_flavor=(1, 0, 1, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    "Lambda_b_zero": _identity("Lambda_b_zero", charge=0, baryon_number=1, strangeness=0, bottomness=-1, net_flavor=(1, 1, 0, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    # Bottom sextet baryons (symmetric light pair).
    "Sigma_b_plus": _identity("Sigma_b_plus", charge=1, baryon_number=1, strangeness=0, bottomness=-1, net_flavor=(2, 0, 0, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    "Sigma_b_zero": _identity("Sigma_b_zero", charge=0, baryon_number=1, strangeness=0, bottomness=-1, net_flavor=(1, 1, 0, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    "Sigma_b_minus": _identity("Sigma_b_minus", charge=-1, baryon_number=1, strangeness=0, bottomness=-1, net_flavor=(0, 2, 0, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    "Xi_b_prime_zero": _identity("Xi_b_prime_zero", charge=0, baryon_number=1, strangeness=-1, bottomness=-1, net_flavor=(1, 0, 1, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    "Xi_b_prime_minus": _identity("Xi_b_prime_minus", charge=-1, baryon_number=1, strangeness=-1, bottomness=-1, net_flavor=(0, 1, 1, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    "Omega_b_minus": _identity("Omega_b_minus", charge=-1, baryon_number=1, strangeness=-2, bottomness=-1, net_flavor=(0, 0, 2, 0, 1), conjugate_component_id=None, particle_assignment="particle"),
    # Charmed mesons D = c qbar and their antiparticles Dbar = cbar q.
    "D_zero": _identity("D_zero", charge=0, baryon_number=0, strangeness=0, charm=1, net_flavor=(-1, 0, 0, 1, 0), conjugate_component_id="Dbar_zero", particle_assignment="particle"),
    "D_plus": _identity("D_plus", charge=1, baryon_number=0, strangeness=0, charm=1, net_flavor=(0, -1, 0, 1, 0), conjugate_component_id="D_minus", particle_assignment="particle"),
    "Ds_plus": _identity("Ds_plus", charge=1, baryon_number=0, strangeness=1, charm=1, net_flavor=(0, 0, -1, 1, 0), conjugate_component_id="Ds_minus", particle_assignment="particle"),
    "Dbar_zero": _identity("Dbar_zero", charge=0, baryon_number=0, strangeness=0, charm=-1, net_flavor=(1, 0, 0, -1, 0), conjugate_component_id="D_zero", particle_assignment="antiparticle"),
    "D_minus": _identity("D_minus", charge=-1, baryon_number=0, strangeness=0, charm=-1, net_flavor=(0, 1, 0, -1, 0), conjugate_component_id="D_plus", particle_assignment="antiparticle"),
    "Ds_minus": _identity("Ds_minus", charge=-1, baryon_number=0, strangeness=-1, charm=-1, net_flavor=(0, 0, 1, -1, 0), conjugate_component_id="Ds_plus", particle_assignment="antiparticle"),
    # Bottom mesons Bbar = b qbar and their antiparticles B = bbar q.
    "B_minus": _identity("B_minus", charge=-1, baryon_number=0, strangeness=0, bottomness=-1, net_flavor=(-1, 0, 0, 0, 1), conjugate_component_id="B_plus", particle_assignment="antiparticle"),
    "Bbar_zero": _identity("Bbar_zero", charge=0, baryon_number=0, strangeness=0, bottomness=-1, net_flavor=(0, -1, 0, 0, 1), conjugate_component_id="B_zero", particle_assignment="antiparticle"),
    "Bbar_s_zero": _identity("Bbar_s_zero", charge=0, baryon_number=0, strangeness=1, bottomness=-1, net_flavor=(0, 0, -1, 0, 1), conjugate_component_id="Bs_zero", particle_assignment="antiparticle"),
    "B_plus": _identity("B_plus", charge=1, baryon_number=0, strangeness=0, bottomness=1, net_flavor=(1, 0, 0, 0, -1), conjugate_component_id="B_minus", particle_assignment="particle"),
    "B_zero": _identity("B_zero", charge=0, baryon_number=0, strangeness=0, bottomness=1, net_flavor=(0, 1, 0, 0, -1), conjugate_component_id="Bbar_zero", particle_assignment="particle"),
    "Bs_zero": _identity("Bs_zero", charge=0, baryon_number=0, strangeness=-1, bottomness=1, net_flavor=(0, 0, 1, 0, -1), conjugate_component_id="Bbar_s_zero", particle_assignment="particle"),
    # Light antibaryon octet and antidecuplet.  Each ID carries the
    # antibaryon's own electric charge, as in the PDG symbol \overline{X}^{Q}.
    "anti_Lambda": _identity("anti_Lambda", charge=0, baryon_number=-1, strangeness=1, net_flavor=(-1, -1, -1, 0, 0), conjugate_component_id="Lambda", particle_assignment="antiparticle"),
    "anti_Sigma_zero": _identity("anti_Sigma_zero", charge=0, baryon_number=-1, strangeness=1, net_flavor=(-1, -1, -1, 0, 0), conjugate_component_id="Sigma_zero", particle_assignment="antiparticle"),
    "anti_Sigma_minus": _identity("anti_Sigma_minus", charge=-1, baryon_number=-1, strangeness=1, net_flavor=(-2, 0, -1, 0, 0), conjugate_component_id="Sigma_plus", particle_assignment="antiparticle"),
    "anti_proton": _identity("anti_proton", charge=-1, baryon_number=-1, strangeness=0, net_flavor=(-2, -1, 0, 0, 0), conjugate_component_id="proton", particle_assignment="antiparticle"),
    "anti_Sigma_plus": _identity("anti_Sigma_plus", charge=1, baryon_number=-1, strangeness=1, net_flavor=(0, -2, -1, 0, 0), conjugate_component_id="Sigma_minus", particle_assignment="antiparticle"),
    "anti_neutron": _identity("anti_neutron", charge=0, baryon_number=-1, strangeness=0, net_flavor=(-1, -2, 0, 0, 0), conjugate_component_id="neutron", particle_assignment="antiparticle"),
    "anti_Xi_plus": _identity("anti_Xi_plus", charge=1, baryon_number=-1, strangeness=2, net_flavor=(0, -1, -2, 0, 0), conjugate_component_id="Xi_minus", particle_assignment="antiparticle"),
    "anti_Xi_zero": _identity("anti_Xi_zero", charge=0, baryon_number=-1, strangeness=2, net_flavor=(-1, 0, -2, 0, 0), conjugate_component_id="Xi_zero", particle_assignment="antiparticle"),
    "anti_Delta_mm": _identity("anti_Delta_mm", charge=-2, baryon_number=-1, strangeness=0, net_flavor=(-3, 0, 0, 0, 0), conjugate_component_id="Delta_pp", particle_assignment="antiparticle"),
    "anti_Delta_minus": _identity("anti_Delta_minus", charge=-1, baryon_number=-1, strangeness=0, net_flavor=(-2, -1, 0, 0, 0), conjugate_component_id="Delta_p", particle_assignment="antiparticle"),
    "anti_Delta_zero": _identity("anti_Delta_zero", charge=0, baryon_number=-1, strangeness=0, net_flavor=(-1, -2, 0, 0, 0), conjugate_component_id="Delta_zero", particle_assignment="antiparticle"),
    "anti_Delta_plus": _identity("anti_Delta_plus", charge=1, baryon_number=-1, strangeness=0, net_flavor=(0, -3, 0, 0, 0), conjugate_component_id="Delta_minus", particle_assignment="antiparticle"),
    "anti_Sigma_star_minus": _identity("anti_Sigma_star_minus", charge=-1, baryon_number=-1, strangeness=1, net_flavor=(-2, 0, -1, 0, 0), conjugate_component_id="Sigma_star_plus", particle_assignment="antiparticle"),
    "anti_Sigma_star_zero": _identity("anti_Sigma_star_zero", charge=0, baryon_number=-1, strangeness=1, net_flavor=(-1, -1, -1, 0, 0), conjugate_component_id="Sigma_star_zero", particle_assignment="antiparticle"),
    "anti_Sigma_star_plus": _identity("anti_Sigma_star_plus", charge=1, baryon_number=-1, strangeness=1, net_flavor=(0, -2, -1, 0, 0), conjugate_component_id="Sigma_star_minus", particle_assignment="antiparticle"),
    "anti_Xi_star_zero": _identity("anti_Xi_star_zero", charge=0, baryon_number=-1, strangeness=2, net_flavor=(-1, 0, -2, 0, 0), conjugate_component_id="Xi_star_zero", particle_assignment="antiparticle"),
    "anti_Xi_star_plus": _identity("anti_Xi_star_plus", charge=1, baryon_number=-1, strangeness=2, net_flavor=(0, -1, -2, 0, 0), conjugate_component_id="Xi_star_minus", particle_assignment="antiparticle"),
    "anti_Omega_plus": _identity("anti_Omega_plus", charge=1, baryon_number=-1, strangeness=3, net_flavor=(0, 0, -3, 0, 0), conjugate_component_id="Omega_minus", particle_assignment="antiparticle"),
}


_CONJUGATE_ASSIGNMENT = {
    "particle": "antiparticle",
    "antiparticle": "particle",
    "self_conjugate": "self_conjugate",
}


def _validate_conjugate_identity_links() -> None:
    """Fail closed unless every declared conjugate is a mutual, CPT-consistent link."""

    for component_id, identity in _COMPONENT_IDENTITIES.items():
        conjugate = identity["conjugate_component_id"]
        if conjugate is None:
            continue
        partner = _COMPONENT_IDENTITIES.get(str(conjugate))
        if partner is None or partner["conjugate_component_id"] != component_id:
            raise ValueError(f"{component_id} has an unregistered or one-way conjugate link")
        if partner["net_flavor"] != {
            key: -int(value) for key, value in identity["net_flavor"].items()
        }:
            raise ValueError(f"{component_id} and its conjugate do not carry opposite net flavor")
        assignment = str(identity["particle_assignment"])
        if (
            partner["particle_assignment"] != _CONJUGATE_ASSIGNMENT[assignment]
            or (conjugate == component_id) != (assignment == "self_conjugate")
        ):
            raise ValueError(f"{component_id} has an inconsistent particle/antiparticle assignment")


_validate_conjugate_identity_links()


# Formal PDG resonance names are notation metadata, not numerical masses.
# https://pdg.lbl.gov/2026/listings/particle_properties.html
COMPONENT_FORMAL_NAMES = {
    "Delta_pp": (r"\Delta(1232)^{++}",),
    "Delta_p": (r"\Delta(1232)^{+}",),
    "Delta_zero": (r"\Delta(1232)^{0}",),
    "Delta_minus": (r"\Delta(1232)^{-}",),
    "Sigma_star_plus": (r"\Sigma(1385)^{+}",),
    "Sigma_star_zero": (r"\Sigma(1385)^{0}",),
    "Sigma_star_minus": (r"\Sigma(1385)^{-}",),
    "Xi_star_zero": (r"\Xi(1530)^{0}",),
    "Xi_star_minus": (r"\Xi(1530)^{-}",),
    "rho_plus": (r"\rho(770)^{+}",),
    "rho_zero": (r"\rho(770)^{0}", r"\rho(770)"),
    "rho_minus": (r"\rho(770)^{-}",),
    "Kstar_plus": (r"K^*(892)^{+}",),
    "Kstar_zero": (r"K^*(892)^{0}",),
    "Kstar_minus": (r"K^*(892)^{-}",),
    "Kstarbar_zero": (r"\overline{K}^*(892)^{0}",),
    "omega": (r"\omega(782)^{0}", r"\omega(782)"),
    "phi": (r"\phi(1020)^{0}", r"\phi(1020)"),
    "a0_980_plus": (r"a_0(980)^{+}",),
    "a0_980_zero": (r"a_0(980)^{0}",),
    "a0_980_minus": (r"a_0(980)^{-}",),
    "a0_1450_plus": (r"a_0(1450)^{+}",),
    "a0_1450_zero": (r"a_0(1450)^{0}",),
    "a0_1450_minus": (r"a_0(1450)^{-}",),
    "K0star_700_plus": (r"K_0^*(700)^{+}", r"K^*_0(700)^{+}"),
    "K0star_700_zero": (r"K_0^*(700)^{0}", r"K^*_0(700)^{0}"),
    "K0star_700_minus": (r"K_0^*(700)^{-}", r"K^*_0(700)^{-}"),
    "K0star_700bar_zero": (r"\overline{K}_0^*(700)^{0}", r"\overline{K}^*_0(700)^{0}"),
    "K0star_1430_plus": (r"K_0^*(1430)^{+}", r"K^*_0(1430)^{+}"),
    "K0star_1430_zero": (r"K_0^*(1430)^{0}", r"K^*_0(1430)^{0}"),
    "K0star_1430_minus": (r"K_0^*(1430)^{-}", r"K^*_0(1430)^{-}"),
    "K0star_1430bar_zero": (r"\overline{K}_0^*(1430)^{0}", r"\overline{K}^*_0(1430)^{0}"),
    "f0_500": (r"f_0(500)^{0}", r"f_0(500)"),
    "f0_980": (r"f_0(980)^{0}", r"f_0(980)"),
    "f0_1370": (r"f_0(1370)^{0}", r"f_0(1370)"),
    "f0_1500": (r"f_0(1500)^{0}", r"f_0(1500)"),
    "f0_1710": (r"f_0(1710)^{0}", r"f_0(1710)"),
    "Sigma_c_pp": (r"\Sigma_c(2455)^{++}",),
    "Sigma_c_plus": (r"\Sigma_c(2455)^{+}",),
    "Sigma_c_zero": (r"\Sigma_c(2455)^{0}",),
    "Xi_b_prime_minus": (r"\Xi_b'(5935)^{-}",),
}


def _plain_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be an integer")
    return value


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _validated_external_state_transform(
    value: Mapping[str, object],
) -> Dict[str, object]:
    expected = {
        "schema",
        "transform_id",
        "physical_component_ids",
        "basis_states",
        "matrix_symbol",
        "parameter_symbols",
        "ket_matrix_entries",
        "outgoing_amplitude_rule",
        "outgoing_matrix_entries",
        "numeric_values_deferred_to_module",
    }
    if set(value) != expected or value.get("schema") != EXTERNAL_STATE_TRANSFORM_SCHEMA:
        raise ValueError("external-state transform is not closed-schema")
    physical_ids = list(value.get("physical_component_ids", []))
    basis_states = list(value.get("basis_states", []))
    parameter_symbols = list(value.get("parameter_symbols", []))
    if (
        not physical_ids
        or len(physical_ids) != len(set(physical_ids))
        or any(not isinstance(item, str) or not item for item in physical_ids)
        or not basis_states
        or any(
            not isinstance(item, Mapping)
            or set(item) != {"component_id", "basis_label"}
            or not isinstance(item.get("component_id"), str)
            or not isinstance(item.get("basis_label"), str)
            for item in basis_states
        )
        or any(not isinstance(item, str) or not item for item in parameter_symbols)
        or value.get("outgoing_amplitude_rule") not in OUTGOING_AMPLITUDE_RULES
        or value.get("numeric_values_deferred_to_module") != 11
    ):
        raise ValueError("external-state transform is malformed")
    basis_ids = [str(item["component_id"]) for item in basis_states]
    expected_pairs = {
        (physical_id, basis_id)
        for physical_id in physical_ids
        for basis_id in basis_ids
    }
    for key in ("ket_matrix_entries", "outgoing_matrix_entries"):
        actual_pairs: set[tuple[str, str]] = set()
        for entry in value.get(key, []):
            if (
                not isinstance(entry, Mapping)
                or set(entry)
                != {"physical_component_id", "basis_component_id", "coefficient_ast"}
                or not isinstance(entry.get("coefficient_ast"), Mapping)
            ):
                raise ValueError("external-state transform matrix entry is malformed")
            pair = (
                str(entry.get("physical_component_id") or ""),
                str(entry.get("basis_component_id") or ""),
            )
            if pair in actual_pairs:
                raise ValueError("external-state transform matrix entry is duplicated")
            actual_pairs.add(pair)
        if actual_pairs != expected_pairs:
            raise ValueError("external-state transform matrix coverage is incomplete")
    result = copy.deepcopy(dict(value))
    result["fingerprint"] = sha256(
        _canonical_json(result).encode("utf-8")
    ).hexdigest()
    return result


# A unitary ket matrix gives outgoing amplitudes from its conjugated coefficients; a non-unitary one (neutral kaons)
# declares the inverse-matrix production weights.
OUTGOING_AMPLITUDE_RULES = ("conjugate_each_ket_coefficient_before_fragment_sum", "inverse_ket_matrix_production_weights")


def _half_reciprocal(symbol: str) -> Dict[str, object]:
    return {"op": "reciprocal", "argument": {"op": "mul", "factors": [{"op": "integer", "value": "2"},
                                                                         {"op": "symbol", "name": symbol}]}}


PHYSICAL_EXTERNAL_STATE_TRANSFORMS: Dict[str, Dict[str, object]] = {
    transform_id: _validated_external_state_transform(
        {
            "schema": EXTERNAL_STATE_TRANSFORM_SCHEMA,
            "transform_id": transform_id,
            "physical_component_ids": physical_ids,
            "basis_states": [
                {"component_id": component, "basis_label": label}
                for component, label in basis_states
            ],
            "matrix_symbol": matrix_symbol,
            "parameter_symbols": parameters,
            "ket_matrix_entries": [
                {
                    "physical_component_id": physical_ids[i],
                    "basis_component_id": basis_states[j][0],
                    "coefficient_ast": coefficient,
                }
                for i, row in enumerate(matrix)
                for j, coefficient in enumerate(row)
            ],
            "outgoing_amplitude_rule": OUTGOING_AMPLITUDE_RULES[1 if production else 0],
            "outgoing_matrix_entries": [
                {
                    "physical_component_id": physical_ids[i],
                    "basis_component_id": basis_states[j][0],
                    "coefficient_ast": production[i][j] if production else
                                       {"op": "complex_conjugate", "argument": coefficient},
                }
                for i, row in enumerate(matrix)
                for j, coefficient in enumerate(row)
            ],
            "numeric_values_deferred_to_module": 11,
        }
    )
    for transform_id, physical_ids, basis_states, matrix_symbol, parameters, matrix, *extra in (
        (
            "eta_eta_prime", ["eta", "eta_prime"],
            [("eta8", "eta_8"), ("P1", "eta_1")], "U_eta", ["theta_P"],
            [
                [{"op": "cos", "argument": "theta_P"},
                 {"op": "negate", "argument": {"op": "sin", "argument": "theta_P"}}],
                [{"op": "sin", "argument": "theta_P"},
                 {"op": "cos", "argument": "theta_P"}],
            ],
        ),
        (
            "omega_phi", ["omega", "phi"],
            [("omega8", "omega_8"), ("V1", "V_1")], "U_V", ["theta_V"],
            [
                [{"op": "sin", "argument": "theta_V"},
                 {"op": "cos", "argument": "theta_V"}],
                [{"op": "negate", "argument": {"op": "cos", "argument": "theta_V"}},
                 {"op": "sin", "argument": "theta_V"}],
            ],
        ),
        (
            "f0_sigma_qqbar", ["f0_980", "f0_500"],
            [("S_3", r"s\bar s"), ("S_n", r"n\bar n")], r"U_S", ["theta_S"],
            [
                [{"op": "cos", "argument": "theta_S"}, {"op": "sin", "argument": "theta_S"}],
                [{"op": "negate", "argument": {"op": "sin", "argument": "theta_S"}},
                 {"op": "cos", "argument": "theta_S"}],
            ],
        ),
        (
            "f0_sigma_tetraquark", ["f0_980", "f0_500"],
            [("S_n", r"n\bar n s\bar s"), ("S_3", r"u\bar u d\bar d")], r"U_S", ["phi_S"],
            [
                [{"op": "cos", "argument": "phi_S"}, {"op": "sin", "argument": "phi_S"}],
                [{"op": "negate", "argument": {"op": "sin", "argument": "phi_S"}},
                 {"op": "cos", "argument": "phi_S"}],
            ],
        ),
        (
            # Quark-glueball mixing: f0 = U_n S_n + U_3 S_3 + U_G G; production goes through the quark slots only.
            "f0_heavy_qqbar", ["f0_1370", "f0_1500", "f0_1710"],
            [("Sh_n", r"n\bar n"), ("Sh_3", r"s\bar s")], r"U_{S_h}", ["U_q_1370_n", "U_q_1370_3", "U_q_1500_n", "U_q_1500_3", "U_q_1710_n", "U_q_1710_3"],
            [[{"op": "symbol", "name": "U_q_1370_n"}, {"op": "symbol", "name": "U_q_1370_3"}], [{"op": "symbol", "name": "U_q_1500_n"}, {"op": "symbol", "name": "U_q_1500_3"}], [{"op": "symbol", "name": "U_q_1710_n"}, {"op": "symbol", "name": "U_q_1710_3"}]],
        ),
        (
            # Quark-glueball mixing: f0 = U_n S_n + U_3 S_3 + U_G G; production goes through the quark slots only.
            "f0_heavy_tetraquark", ["f0_1370", "f0_1500", "f0_1710"],
            [("Sh_n", r"n\bar n s\bar s"), ("Sh_3", r"u\bar u d\bar d")], r"U_{S_h}", ["U_t_1370_n", "U_t_1370_3", "U_t_1500_n", "U_t_1500_3", "U_t_1710_n", "U_t_1710_3"],
            [[{"op": "symbol", "name": "U_t_1370_n"}, {"op": "symbol", "name": "U_t_1370_3"}], [{"op": "symbol", "name": "U_t_1500_n"}, {"op": "symbol", "name": "U_t_1500_3"}], [{"op": "symbol", "name": "U_t_1710_n"}, {"op": "symbol", "name": "U_t_1710_3"}]],
        ),
        (
            "neutral_kaon", ["K_S_zero", "K_L_zero"],
            [("K_zero", "K_zero"), ("Kbar_zero", "Kbar_zero")],
            "U_K", ["epsilon_K", "p_K", "q_K"],
            [
                [{"op": "symbol", "name": "p_K"}, {"op": "symbol", "name": "q_K"}],
                [{"op": "symbol", "name": "p_K"},
                 {"op": "negate", "argument": {"op": "symbol", "name": "q_K"}}],
            ],
            # |p_K| != |q_K| makes K_S, K_L nonorthogonal: a prepared state A_0 K0 + A_0bar K0bar = A_S K_S + A_L K_L
            # gives A_S = A_0/(2p_K) + A_0bar/(2q_K), A_L = A_0/(2p_K) - A_0bar/(2q_K), not the bra overlaps p_K^*, q_K^*.
            [
                [_half_reciprocal("p_K"), _half_reciprocal("q_K")],
                [_half_reciprocal("p_K"), {"op": "negate", "argument": _half_reciprocal("q_K")}],
            ],
        ),
    )
    for production in [extra[0] if extra else None]
}


def exact_rat(numerator: int, denominator: int = 1) -> Dict[str, object]:
    """Return a canonical exact rational node."""

    numerator = _plain_int(numerator, "rat.numerator")
    denominator = _plain_int(denominator, "rat.denominator")
    if denominator == 0:
        raise ValueError("rat.denominator must be nonzero")
    value = Fraction(numerator, denominator)
    return {
        "op": "rat",
        "numerator": value.numerator,
        "denominator": value.denominator,
    }


def _coerce_exact(value: object) -> Dict[str, object]:
    if isinstance(value, bool):
        raise ValueError("booleans are not exact scalar expressions")
    if isinstance(value, int):
        return exact_rat(value)
    if isinstance(value, Mapping):
        return normalize_exact_ast(value)
    raise ValueError("exact scalar expressions must be integer or AST objects")


def _split_rational_factor(
    node: Mapping[str, object],
) -> Tuple[Fraction, Dict[str, object] | None]:
    op = str(node["op"])
    if op == "rat":
        return (
            Fraction(int(node["numerator"]), int(node["denominator"])),
            None,
        )
    if op == "neg":
        coefficient, core = _split_rational_factor(node["arg"])
        return -coefficient, core
    if op == "mul":
        coefficient = Fraction(1)
        nonrational: List[Dict[str, object]] = []
        for raw in node["args"]:
            child_coefficient, child_core = _split_rational_factor(raw)
            coefficient *= child_coefficient
            if child_core is not None:
                nonrational.append(child_core)
        if not nonrational:
            return coefficient, None
        if len(nonrational) == 1:
            return coefficient, nonrational[0]
        return coefficient, {"op": "mul", "args": nonrational}
    return Fraction(1), copy.deepcopy(dict(node))


def exact_sqrt(value: object) -> Dict[str, object]:
    """Return a normalized square-root node over an exact nonnegative scalar."""

    return normalize_exact_ast({"op": "sqrt", "arg": _coerce_exact(value)})


def exact_neg(value: object) -> Dict[str, object]:
    """Return a normalized exact negation."""

    return normalize_exact_ast({"op": "neg", "arg": _coerce_exact(value)})


def exact_mul(*values: object) -> Dict[str, object]:
    """Return a canonical exact product."""

    return normalize_exact_ast(
        {"op": "mul", "args": [_coerce_exact(value) for value in values]}
    )


def exact_add(*values: object) -> Dict[str, object]:
    """Return a canonical exact sum with like structural radicals combined."""

    return normalize_exact_ast(
        {"op": "add", "args": [_coerce_exact(value) for value in values]}
    )


def normalize_exact_ast(raw: Mapping[str, object]) -> Dict[str, object]:
    """Validate and canonicalize one closed exact-scalar AST.

    Unknown keys and all noninteger numeric leaves are rejected.  The returned
    tree is JSON-safe and stable under repeated normalization.
    """

    if not isinstance(raw, Mapping):
        raise ValueError("exact scalar AST node must be an object")
    op = raw.get("op")
    if not isinstance(op, str) or op not in EXACT_AST_OPS:
        raise ValueError(f"exact scalar AST op must be one of {sorted(EXACT_AST_OPS)}")

    if op == "rat":
        if set(raw) != {"op", "numerator", "denominator"}:
            raise ValueError("rat node has unknown or missing keys")
        return exact_rat(
            _plain_int(raw["numerator"], "rat.numerator"),
            _plain_int(raw["denominator"], "rat.denominator"),
        )

    if op in {"sqrt", "neg"}:
        if set(raw) != {"op", "arg"}:
            raise ValueError(f"{op} node has unknown or missing keys")
        if not isinstance(raw["arg"], Mapping):
            raise ValueError(f"{op}.arg must be an exact AST node")
        child = normalize_exact_ast(raw["arg"])
        if op == "neg":
            if child["op"] == "rat":
                return exact_rat(
                    -int(child["numerator"]), int(child["denominator"])
                )
            if child["op"] == "neg":
                return copy.deepcopy(child["arg"])
            return {"op": "neg", "arg": child}

        if child["op"] != "rat":
            return {"op": "sqrt", "arg": child}
        numerator = int(child["numerator"])
        denominator = int(child["denominator"])
        if numerator < 0:
            raise ValueError("sqrt of a negative rational is not supported")
        if numerator == 0:
            return exact_rat(0)
        root_num = isqrt(numerator)
        root_den = isqrt(denominator)
        if root_num * root_num == numerator and root_den * root_den == denominator:
            return exact_rat(root_num, root_den)
        return {"op": "sqrt", "arg": child}

    if set(raw) != {"op", "args"}:
        raise ValueError(f"{op} node has unknown or missing keys")
    raw_args = raw["args"]
    if not isinstance(raw_args, list):
        raise ValueError(f"{op}.args must be a list")
    normalized_args = []
    for child in raw_args:
        if not isinstance(child, Mapping):
            raise ValueError(f"{op}.args entries must be exact AST nodes")
        normalized = normalize_exact_ast(child)
        if normalized["op"] == op:
            normalized_args.extend(copy.deepcopy(normalized["args"]))
        else:
            normalized_args.append(normalized)

    if op == "mul":
        coefficient = Fraction(1)
        factors: List[Dict[str, object]] = []
        for child in normalized_args:
            child_coefficient, child_core = _split_rational_factor(child)
            coefficient *= child_coefficient
            if child_core is not None:
                if child_core.get("op") == "mul":
                    factors.extend(copy.deepcopy(child_core["args"]))
                else:
                    factors.append(child_core)
        if coefficient == 0:
            return exact_rat(0)
        factors.sort(key=_canonical_json)
        if not factors:
            return exact_rat(coefficient.numerator, coefficient.denominator)
        rational = exact_rat(coefficient.numerator, coefficient.denominator)
        if rational != exact_rat(1):
            factors.insert(0, rational)
        if len(factors) == 1:
            return factors[0]
        return {"op": "mul", "args": factors}

    grouped: Dict[str, Tuple[Dict[str, object] | None, Fraction]] = {}
    for child in normalized_args:
        coefficient, core = _split_rational_factor(child)
        key = "__rational__" if core is None else _canonical_json(core)
        if key in grouped:
            old_core, old_coefficient = grouped[key]
            grouped[key] = (old_core, old_coefficient + coefficient)
        else:
            grouped[key] = (core, coefficient)
    terms: List[Dict[str, object]] = []
    for key in sorted(grouped):
        core, coefficient = grouped[key]
        if coefficient == 0:
            continue
        if core is None:
            terms.append(exact_rat(coefficient.numerator, coefficient.denominator))
            continue
        if coefficient == 1:
            terms.append(core)
        elif coefficient == -1:
            terms.append({"op": "neg", "arg": core})
        else:
            terms.append(
                normalize_exact_ast(
                    {
                        "op": "mul",
                        "args": [
                            exact_rat(coefficient.numerator, coefficient.denominator),
                            core,
                        ],
                    }
                )
            )
    terms.sort(key=_canonical_json)
    if not terms:
        return exact_rat(0)
    if len(terms) == 1:
        return terms[0]
    return {"op": "add", "args": terms}


ONE = exact_rat(1)
MINUS_ONE = exact_rat(-1)
SQRT_HALF = exact_sqrt(exact_rat(1, 2))
SQRT_SIXTH = exact_sqrt(exact_rat(1, 6))
SQRT_THIRD = exact_sqrt(exact_rat(1, 3))
MINUS_SQRT_HALF = exact_neg(SQRT_HALF)
MINUS_TWO_SQRT_SIXTH = exact_mul(-2, SQRT_SIXTH)


def _entry(indices: Sequence[int], coefficient: Mapping[str, object]) -> Dict[str, object]:
    return {
        "indices": [
            _plain_int(value, "component entry index") for value in indices
        ],
        "coefficient": normalize_exact_ast(coefficient),
    }


def _component(
    component_id: str,
    latex: str,
    entries: Sequence[Tuple[Sequence[int], Mapping[str, object]]],
) -> Dict[str, object]:
    if component_id not in _COMPONENT_IDENTITIES:
        raise ValueError(f"missing canonical identity for component {component_id!r}")
    return {
        "component_id": component_id,
        "latex": latex,
        "canonical_identity": copy.deepcopy(_COMPONENT_IDENTITIES[component_id]),
        "entries": [_entry(indices, coefficient) for indices, coefficient in entries],
    }


def _matrix_octet_components(
    neutral_octet_id: str,
    neutral_octet_latex: str,
    *,
    positive_id: str,
    positive_latex: str,
    negative_id: str,
    negative_latex: str,
    upper_strange_id: str,
    upper_strange_latex: str,
    neutral_strange_id: str,
    neutral_strange_latex: str,
    lower_strange_id: str,
    lower_strange_latex: str,
    antineutral_strange_id: str,
    antineutral_strange_latex: str,
) -> List[Dict[str, object]]:
    return [
        _component(
            positive_id,
            positive_latex,
            [([1, 2], ONE)],
        ),
        _component(
            negative_id,
            negative_latex,
            [([2, 1], ONE)],
        ),
        _component(
            "pi_zero" if neutral_octet_id == "eta8" else "rho_zero",
            r"\pi^0" if neutral_octet_id == "eta8" else r"\rho^0",
            [([1, 1], SQRT_HALF), ([2, 2], MINUS_SQRT_HALF)],
        ),
        _component(
            neutral_octet_id,
            neutral_octet_latex,
            [
                ([1, 1], SQRT_SIXTH),
                ([2, 2], SQRT_SIXTH),
                ([3, 3], MINUS_TWO_SQRT_SIXTH),
            ],
        ),
        _component(
            upper_strange_id,
            upper_strange_latex,
            [([1, 3], ONE)],
        ),
        _component(
            neutral_strange_id,
            neutral_strange_latex,
            [([2, 3], ONE)],
        ),
        _component(
            lower_strange_id,
            lower_strange_latex,
            [([3, 1], ONE)],
        ),
        _component(
            antineutral_strange_id,
            antineutral_strange_latex,
            [([3, 2], ONE)],
        ),
    ]


P8_COMPONENTS = _matrix_octet_components(
    "eta8",
    r"\eta_8",
    positive_id="pi_plus",
    positive_latex=r"\pi^+",
    negative_id="pi_minus",
    negative_latex=r"\pi^-",
    upper_strange_id="K_plus",
    upper_strange_latex=r"K^+",
    neutral_strange_id="K_zero",
    neutral_strange_latex=r"K^0",
    lower_strange_id="K_minus",
    lower_strange_latex=r"K^-",
    antineutral_strange_id="Kbar_zero",
    antineutral_strange_latex=r"\bar K^0",
)

V8_COMPONENTS = _matrix_octet_components(
    "omega8",
    r"\omega_8",
    positive_id="rho_plus",
    positive_latex=r"\rho^+",
    negative_id="rho_minus",
    negative_latex=r"\rho^-",
    upper_strange_id="Kstar_plus",
    upper_strange_latex=r"K^{*+}",
    neutral_strange_id="Kstar_zero",
    neutral_strange_latex=r"K^{*0}",
    lower_strange_id="Kstar_minus",
    lower_strange_latex=r"K^{*-}",
    antineutral_strange_id="Kstarbar_zero",
    antineutral_strange_latex=r"\bar K^{*0}",
)


def _matrix_entry(
    registry_key: str,
    field_kind: str,
    components: Sequence[Mapping[str, object]],
    *,
    nonet: bool,
) -> Dict[str, object]:
    transform = PHYSICAL_EXTERNAL_STATE_TRANSFORMS.get(
        {"P_nonet": "eta_eta_prime", "V_nonet": "omega_phi"}.get(registry_key)
    )
    result = {
        "schema": REGISTRY_ENTRY_SCHEMA,
        "registry_key": registry_key,
        "hadron_kind": "meson",
        "multiplet_family": field_kind,
        "representation_content": (
            [{"p": 1, "q": 1}, {"p": 0, "q": 0}]
            if nonet
            else [{"p": 1, "q": 1}]
        ),
        "annihilation_tensor": {
            "index_order": ["upper", "lower"],
            "index_origin": 1,
            "index_dimension": 3,
            "symmetry": "matrix",
            "traceless": not nonet,
        },
        "production_transform": {
            "kind": "external_field_transpose",
            "coordinate_permutation": [1, 0],
            "production_index_order": ["upper", "lower"],
        },
        "components": copy.deepcopy(list(components)),
        "alternative_embeddings": [],
        "mixing_basis": {
            "status": (
                "declared_external_state_transform"
                if transform is not None
                else "undeclared"
            ),
            "basis_components": [
                state["component_id"] for state in transform["basis_states"]
            ] if transform is not None else [],
            "physical_state_map": (
                {
                    "transform_id": transform["transform_id"],
                    "transform_fingerprint": transform["fingerprint"],
                    "basis_labels": [state["basis_label"] for state in transform["basis_states"]],
                }
                if transform is not None
                else None
            ),
        },
        "source_convention": "references/particle-tensors.md",
    }
    if nonet:
        singlet_id = "P1" if registry_key == "P_nonet" else "V1"
        singlet_latex = r"\eta_1" if singlet_id == "P1" else r"V_1"
        result["components"].append(
            _component(
                singlet_id,
                singlet_latex,
                [
                    ([1, 1], SQRT_THIRD),
                    ([2, 2], SQRT_THIRD),
                    ([3, 3], SQRT_THIRD),
                ],
            )
        )
    return result

_NOT_APPLICABLE_MIXING_BASIS = {
    "status": "not_applicable",
    "basis_components": [],
    "physical_state_map": None,
}


def _heavy_antitriplet_baryon_entry(
    registry_key: str,
    multiplet_family: str,
    components: Sequence[Tuple[str, str]],
) -> Dict[str, object]:
    """Return one ground-state heavy antitriplet baryon multiplet.

    ``components`` gives ``(component_id, latex)`` for the light ``ds``, ``us``
    and ``ud`` diquarks, i.e. for ``(B_Q)^{23}``, ``(B_Q)^{13}`` and
    ``(B_Q)^{12}``.  The one-lower-index field is
    ``(B_Q)_i = (1/2) epsilon_{ijk} (B_Q)^{jk}``, so its middle entry carries a
    minus sign, e.g. ``(B_c)_i = (Xi_c^0, -Xi_c^+, Lambda_c^+)``.
    """

    (ds_id, ds_latex), (us_id, us_latex), (ud_id, ud_latex) = components
    return {
        "schema": REGISTRY_ENTRY_SCHEMA,
        "registry_key": registry_key,
        "hadron_kind": "baryon",
        "multiplet_family": multiplet_family,
        "representation_content": [{"p": 0, "q": 1}],
        "annihilation_tensor": {
            "index_order": ["lower"],
            "index_origin": 1,
            "index_dimension": 3,
            "symmetry": "none",
            "traceless": False,
        },
        "production_transform": {
            "kind": "representation_dual_transpose",
            "coordinate_permutation": [0],
            "production_index_order": ["upper"],
        },
        "components": [
            _component(ds_id, ds_latex, [([1], ONE)]),
            _component(us_id, us_latex, [([2], MINUS_ONE)]),
            _component(ud_id, ud_latex, [([3], ONE)]),
        ],
        "alternative_embeddings": [
            {
                "embedding_id": "antisymmetric_two_upper",
                "index_order": ["upper", "upper"],
                "symmetry": "fully_antisymmetric",
                "canonical_indices": "strictly_increasing",
                "components": [
                    _component(ud_id, ud_latex, [([1, 2], ONE)]),
                    _component(us_id, us_latex, [([1, 3], ONE)]),
                    _component(ds_id, ds_latex, [([2, 3], ONE)]),
                ],
                "dual_relation": {
                    "kind": "levi_civita_contraction",
                    "coefficient": exact_rat(1, 2),
                },
            }
        ],
        "mixing_basis": copy.deepcopy(_NOT_APPLICABLE_MIXING_BASIS),
        "source_convention": "references/particle-tensors.md",
    }


_SEXTET_COORDINATES = ([1, 1], [1, 2], [2, 2], [1, 3], [2, 3], [3, 3])


def _heavy_sextet_baryon_entry(
    registry_key: str,
    multiplet_family: str,
    components: Sequence[Tuple[str, str]],
) -> Dict[str, object]:
    """Return one ground-state heavy sextet baryon multiplet.

    ``(B_Q^{(6)})^{ij}`` is symmetric; ``components`` gives the
    ``(component_id, latex)`` pairs at the canonical coordinates 11, 12, 22,
    13, 23 and 33 (light ``uu, ud, dd, us, ds, ss``).  Off-diagonal entries
    carry ``1/sqrt(2)`` so that every component is unit normalized.
    """

    return {
        "schema": REGISTRY_ENTRY_SCHEMA,
        "registry_key": registry_key,
        "hadron_kind": "baryon",
        "multiplet_family": multiplet_family,
        "representation_content": [{"p": 2, "q": 0}],
        "annihilation_tensor": {
            "index_order": ["upper", "upper"],
            "index_origin": 1,
            "index_dimension": 3,
            "symmetry": "fully_symmetric",
            "traceless": False,
        },
        "production_transform": {
            "kind": "representation_dual_transpose",
            "coordinate_permutation": [0, 1],
            "production_index_order": ["lower", "lower"],
        },
        "components": [
            _component(
                component_id,
                latex,
                [(coordinate, ONE if coordinate[0] == coordinate[1] else SQRT_HALF)],
            )
            for coordinate, (component_id, latex) in zip(
                _SEXTET_COORDINATES, components, strict=True
            )
        ],
        "alternative_embeddings": [],
        "mixing_basis": copy.deepcopy(_NOT_APPLICABLE_MIXING_BASIS),
        "source_convention": "references/particle-tensors.md",
    }


def _heavy_meson_entry(
    registry_key: str,
    multiplet_family: str,
    components: Sequence[Tuple[str, str]],
) -> Dict[str, object]:
    """Return one ground-state heavy-meson flavor antitriplet.

    ``(H_Q)_i ~ Q qbar_i`` is a ``3bar`` with one lower index.  Only hadrons
    that contain the decaying heavy quark are parents; a heavy-antiquark meson
    decay is the charge-conjugate process and never a target.  ``components``
    lists the light antiquark flavors u, d, s in index order.
    """

    return {
        "schema": REGISTRY_ENTRY_SCHEMA,
        "registry_key": registry_key,
        "hadron_kind": "meson",
        "multiplet_family": multiplet_family,
        "representation_content": [{"p": 0, "q": 1}],
        "annihilation_tensor": {
            "index_order": ["lower"],
            "index_origin": 1,
            "index_dimension": 3,
            "symmetry": "none",
            "traceless": False,
        },
        "production_transform": {
            "kind": "representation_dual_transpose",
            "coordinate_permutation": [0],
            "production_index_order": ["upper"],
        },
        "components": [
            _component(component_id, latex, [([index], ONE)])
            for index, (component_id, latex) in enumerate(components, start=1)
        ],
        "alternative_embeddings": [],
        "mixing_basis": copy.deepcopy(_NOT_APPLICABLE_MIXING_BASIS),
        "source_convention": "references/particle-tensors.md",
    }


REGISTRY: Dict[str, Dict[str, object]] = {
    "B_c_bar3": _heavy_antitriplet_baryon_entry(
        "B_c_bar3",
        "charmed_baryon_antitriplet",
        (("Xi_c_zero", r"\Xi_c^0"), ("Xi_c_plus", r"\Xi_c^+"), ("Lambda_c_plus", r"\Lambda_c^+")),
    ),
    "B_n_octet": {
        "schema": REGISTRY_ENTRY_SCHEMA,
        "registry_key": "B_n_octet",
        "hadron_kind": "baryon",
        "multiplet_family": "light_baryon_octet",
        "representation_content": [{"p": 1, "q": 1}],
        "annihilation_tensor": {
            "index_order": ["upper", "lower"],
            "index_origin": 1,
            "index_dimension": 3,
            "symmetry": "matrix",
            "traceless": True,
        },
        "production_transform": {
            "kind": "external_field_transpose",
            "coordinate_permutation": [1, 0],
            "production_index_order": ["upper", "lower"],
        },
        "components": [
            _component(
                "Lambda",
                r"\Lambda",
                [
                    ([1, 1], SQRT_SIXTH),
                    ([2, 2], SQRT_SIXTH),
                    ([3, 3], MINUS_TWO_SQRT_SIXTH),
                ],
            ),
            _component(
                "Sigma_zero",
                r"\Sigma^0",
                [([1, 1], SQRT_HALF), ([2, 2], MINUS_SQRT_HALF)],
            ),
            _component("Sigma_plus", r"\Sigma^+", [([1, 2], ONE)]),
            _component("proton", "p", [([1, 3], ONE)]),
            _component("Sigma_minus", r"\Sigma^-", [([2, 1], ONE)]),
            _component("neutron", "n", [([2, 3], ONE)]),
            _component("Xi_minus", r"\Xi^-", [([3, 1], ONE)]),
            _component("Xi_zero", r"\Xi^0", [([3, 2], ONE)]),
        ],
        "alternative_embeddings": [
            {
                "embedding_id": "rank_three_quark_flow",
                "index_order": ["lower", "lower", "lower"],
                "symmetry": "antisymmetric_first_pair",
                "relation": {
                    "kind": "levi_civita_embedding",
                    "formula": "B_T[a,b,c]=epsilon[a,b,x] B_T[x,c]",
                },
            }
        ],
        "mixing_basis": {
            "status": "not_applicable",
            "basis_components": [],
            "physical_state_map": None,
        },
        "source_convention": "references/particle-tensors.md",
    },
    "B_D_decuplet": {
        "schema": REGISTRY_ENTRY_SCHEMA,
        "registry_key": "B_D_decuplet",
        "hadron_kind": "baryon",
        "multiplet_family": "light_baryon_decuplet",
        "representation_content": [{"p": 3, "q": 0}],
        "annihilation_tensor": {
            "index_order": ["upper", "upper", "upper"],
            "index_origin": 1,
            "index_dimension": 3,
            "symmetry": "fully_symmetric",
            "traceless": False,
        },
        "production_transform": {
            "kind": "representation_dual_transpose",
            "coordinate_permutation": [0, 1, 2],
            "production_index_order": ["lower", "lower", "lower"],
        },
        "components": [
            _component("Delta_pp", r"\Delta^{++}", [([1, 1, 1], ONE)]),
            _component("Delta_p", r"\Delta^+", [([1, 1, 2], SQRT_THIRD)]),
            _component("Delta_zero", r"\Delta^0", [([1, 2, 2], SQRT_THIRD)]),
            _component("Delta_minus", r"\Delta^-", [([2, 2, 2], ONE)]),
            _component("Sigma_star_plus", r"\Sigma^{*+}", [([1, 1, 3], SQRT_THIRD)]),
            _component("Sigma_star_zero", r"\Sigma^{*0}", [([1, 2, 3], SQRT_SIXTH)]),
            _component("Sigma_star_minus", r"\Sigma^{*-}", [([2, 2, 3], SQRT_THIRD)]),
            _component("Xi_star_zero", r"\Xi^{*0}", [([1, 3, 3], SQRT_THIRD)]),
            _component("Xi_star_minus", r"\Xi^{*-}", [([2, 3, 3], SQRT_THIRD)]),
            _component("Omega_minus", r"\Omega^-", [([3, 3, 3], ONE)]),
        ],
        "alternative_embeddings": [],
        "mixing_basis": {
            "status": "not_applicable",
            "basis_components": [],
            "physical_state_map": None,
        },
        "source_convention": "references/particle-tensors.md",
    },
    "P8": _matrix_entry(
        "P8", "light_pseudoscalar_octet", P8_COMPONENTS, nonet=False
    ),
    "P_nonet": _matrix_entry(
        "P_nonet", "light_pseudoscalar_nonet", P8_COMPONENTS, nonet=True
    ),
    "V8": _matrix_entry(
        "V8", "light_vector_octet", V8_COMPONENTS, nonet=False
    ),
    "V_nonet": _matrix_entry(
        "V_nonet", "light_vector_nonet", V8_COMPONENTS, nonet=True
    ),
}


def _scalar_nonet_entry(registry_key: str, family: str, transform_id: str, *, a0: str, kappa: str, slot: str,
                        latex: tuple[str, str, str]) -> Dict[str, object]:
    """A light or heavy scalar nonet; both structures share the matrix, the transform names the isoscalars."""

    a, k, n = latex
    components = [
        _component(f"{a0}_plus", rf"{a}^+", [([1, 2], ONE)]),
        _component(f"{a0}_minus", rf"{a}^-", [([2, 1], ONE)]),
        _component(f"{a0}_zero", rf"{a}^0", [([1, 1], SQRT_HALF), ([2, 2], MINUS_SQRT_HALF)]),
        _component(f"{kappa}_plus", rf"{k}^+", [([1, 3], ONE)]),
        _component(f"{kappa}_zero", rf"{k}^0", [([2, 3], ONE)]),
        _component(f"{kappa}_minus", rf"{k}^-", [([3, 1], ONE)]),
        _component(f"{kappa}bar_zero", rf"\bar {k}^0", [([3, 2], ONE)]),
        _component(f"{slot}_n", rf"{n}_n", [([1, 1], SQRT_HALF), ([2, 2], SQRT_HALF)]),
        _component(f"{slot}_3", rf"{n}_3", [([3, 3], ONE)]),
    ]
    entry = _matrix_entry(registry_key, family, components, nonet=False)
    transform = PHYSICAL_EXTERNAL_STATE_TRANSFORMS[transform_id]
    entry["representation_content"] = [{"p": 1, "q": 1}, {"p": 0, "q": 0}]
    entry["annihilation_tensor"]["traceless"] = False
    entry["mixing_basis"] = {
        "status": "declared_external_state_transform",
        "basis_components": [state["component_id"] for state in transform["basis_states"]],
        "physical_state_map": {"transform_id": transform["transform_id"],
                               "transform_fingerprint": transform["fingerprint"],
                               "basis_labels": [state["basis_label"] for state in transform["basis_states"]]},
    }
    return entry


REGISTRY.update({
    "S_nonet": _scalar_nonet_entry("S_nonet", "light_scalar_nonet_qqbar", "f0_sigma_qqbar", a0="a0_980",
                                   kappa="K0star_700", slot="S", latex=("a_0(980)", "K_0^*(700)", "S")),
    "S_nonet_4q": _scalar_nonet_entry("S_nonet_4q", "light_scalar_nonet_tetraquark", "f0_sigma_tetraquark",
                                      a0="a0_980", kappa="K0star_700", slot="S", latex=("a_0(980)", "K_0^*(700)", "S")),
    "Sh_nonet": _scalar_nonet_entry("Sh_nonet", "heavy_scalar_nonet_qqbar", "f0_heavy_qqbar", a0="a0_1450",
                                    kappa="K0star_1430", slot="Sh", latex=("a_0(1450)", "K_0^*(1430)", "S'")),
    "Sh_nonet_4q": _scalar_nonet_entry("Sh_nonet_4q", "heavy_scalar_nonet_tetraquark", "f0_heavy_tetraquark",
                                       a0="a0_1450", kappa="K0star_1430", slot="Sh", latex=("a_0(1450)", "K_0^*(1430)", "S'")),
})

# Every scalar-meson component, basis and physical: a product B(X -> S Y) B(S -> a b) is admitted only for these S.
def run_external_state_transforms(registry_keys: Sequence[str]) -> Dict[str, Dict[str, object]]:
    """The external-state transforms of one run: each its registry entries declare, then every undeclared one
    (K^0, K-bar^0 -> K_S, K_L) whose basis no declared transform shares. Two structures of one nonet share basis
    states, so only the run's own entry decides which mixing applies."""

    declared = [entry["mixing_basis"]["physical_state_map"]["transform_id"] for entry in
                (REGISTRY[key] for key in dict.fromkeys(registry_keys) if key in REGISTRY)
                if (entry.get("mixing_basis") or {}).get("physical_state_map")]
    transforms = {transform_id: PHYSICAL_EXTERNAL_STATE_TRANSFORMS[transform_id] for transform_id in declared}
    covered = {row["component_id"] for transform in transforms.values() for row in transform["basis_states"]}
    for transform_id, transform in PHYSICAL_EXTERNAL_STATE_TRANSFORMS.items():
        if not covered & {row["component_id"] for row in transform["basis_states"]}:
            transforms.setdefault(transform_id, transform)
    return transforms


SCALAR_COMPONENT_IDS = frozenset(
    {row["component_id"] for key in ("S_nonet", "Sh_nonet") for row in REGISTRY[key]["components"]}
    | {cid for tid in ("f0_sigma_qqbar", "f0_heavy_qqbar")
       for cid in PHYSICAL_EXTERNAL_STATE_TRANSFORMS[tid]["physical_component_ids"]})

# Light antibaryon display names.  Component IDs and conjugate links live in
# the identity authority table above.
_LIGHT_ANTIBARYON_LATEX = {
    "anti_Lambda": r"\overline{\Lambda}",
    "anti_Sigma_zero": r"\overline{\Sigma}^0",
    "anti_Sigma_minus": r"\overline{\Sigma}^-",
    "anti_proton": r"\overline{p}",
    "anti_Sigma_plus": r"\overline{\Sigma}^+",
    "anti_neutron": r"\overline{n}",
    "anti_Xi_plus": r"\overline{\Xi}^+",
    "anti_Xi_zero": r"\overline{\Xi}^0",
    "anti_Delta_mm": r"\overline{\Delta}^{--}",
    "anti_Delta_minus": r"\overline{\Delta}^-",
    "anti_Delta_zero": r"\overline{\Delta}^0",
    "anti_Delta_plus": r"\overline{\Delta}^+",
    "anti_Sigma_star_minus": r"\overline{\Sigma}^{*-}",
    "anti_Sigma_star_zero": r"\overline{\Sigma}^{*0}",
    "anti_Sigma_star_plus": r"\overline{\Sigma}^{*+}",
    "anti_Xi_star_zero": r"\overline{\Xi}^{*0}",
    "anti_Xi_star_plus": r"\overline{\Xi}^{*+}",
    "anti_Omega_plus": r"\overline{\Omega}^+",
}


def _light_antibaryon_entry(
    registry_key: str,
    multiplet_family: str,
    baryon_registry_key: str,
    *,
    annihilation_order: Sequence[str],
    reverse_indices: bool,
    production_transform: Mapping[str, object],
    alternative_embeddings: Sequence[Mapping[str, object]],
) -> Dict[str, object]:
    """Return the light antibaryon multiplet ``Bbar = B^dagger``.

    Every antibaryon component is the conjugate of one registered baryon
    component.  The exact coefficients are real and are kept; conjugation
    exchanges upper and lower indices.  For the octet this exchanges the two
    matrix positions (``Bbar^i_j`` holds the coefficient of ``B^j_i``); the
    decuplet's three upper indices simply become three lower indices.
    """

    baryon = REGISTRY[baryon_registry_key]
    representation = [
        {"p": int(item["q"]), "q": int(item["p"])}
        for item in baryon["representation_content"]
    ]
    components = []
    for component in baryon["components"]:
        antibaryon_id = str(
            _COMPONENT_IDENTITIES[component["component_id"]]["conjugate_component_id"]
        )
        components.append(
            _component(
                antibaryon_id,
                _LIGHT_ANTIBARYON_LATEX[antibaryon_id],
                [
                    (
                        list(reversed(entry["indices"]))
                        if reverse_indices
                        else list(entry["indices"]),
                        entry["coefficient"],
                    )
                    for entry in component["entries"]
                ],
            )
        )
    tensor = baryon["annihilation_tensor"]
    return {
        "schema": REGISTRY_ENTRY_SCHEMA,
        "registry_key": registry_key,
        "hadron_kind": "baryon",
        "multiplet_family": multiplet_family,
        "representation_content": representation,
        "annihilation_tensor": {
            "index_order": list(annihilation_order),
            "index_origin": 1,
            "index_dimension": 3,
            "symmetry": tensor["symmetry"],
            "traceless": tensor["traceless"],
        },
        "production_transform": copy.deepcopy(dict(production_transform)),
        "components": components,
        "alternative_embeddings": copy.deepcopy(list(alternative_embeddings)),
        "mixing_basis": copy.deepcopy(_NOT_APPLICABLE_MIXING_BASIS),
        "source_convention": "references/particle-tensors.md",
    }


# Initial-state heavy hadrons and final-state light antibaryons.  Final states
# carrying c or b are outside the current registry.
REGISTRY.update(
    {
        "B_c_6": _heavy_sextet_baryon_entry(
            "B_c_6",
            "charmed_baryon_sextet",
            (
                ("Sigma_c_pp", r"\Sigma_c^{++}"),
                ("Sigma_c_plus", r"\Sigma_c^+"),
                ("Sigma_c_zero", r"\Sigma_c^0"),
                ("Xi_c_prime_plus", r"\Xi_c^{\prime+}"),
                ("Xi_c_prime_zero", r"\Xi_c^{\prime0}"),
                ("Omega_c_zero", r"\Omega_c^0"),
            ),
        ),
        "B_b_bar3": _heavy_antitriplet_baryon_entry(
            "B_b_bar3",
            "bottom_baryon_antitriplet",
            (("Xi_b_minus", r"\Xi_b^-"), ("Xi_b_zero", r"\Xi_b^0"), ("Lambda_b_zero", r"\Lambda_b^0")),
        ),
        "B_b_6": _heavy_sextet_baryon_entry(
            "B_b_6",
            "bottom_baryon_sextet",
            (
                ("Sigma_b_plus", r"\Sigma_b^+"),
                ("Sigma_b_zero", r"\Sigma_b^0"),
                ("Sigma_b_minus", r"\Sigma_b^-"),
                ("Xi_b_prime_zero", r"\Xi_b^{\prime0}"),
                ("Xi_b_prime_minus", r"\Xi_b^{\prime-}"),
                ("Omega_b_minus", r"\Omega_b^-"),
            ),
        ),
        "D_meson_bar3": _heavy_meson_entry(
            "D_meson_bar3",
            "charmed_meson_antitriplet",
            (("D_zero", r"D^0"), ("D_plus", r"D^+"), ("Ds_plus", r"D_s^+")),
        ),
        "Bbar_meson_bar3": _heavy_meson_entry(
            "Bbar_meson_bar3",
            "bottom_meson_antitriplet",
            (("B_minus", r"B^-"), ("Bbar_zero", r"\bar B^0"), ("Bbar_s_zero", r"\bar B_s^0")),
        ),
        "Bbar_n_octet": _light_antibaryon_entry(
            "Bbar_n_octet",
            "light_antibaryon_octet",
            "B_n_octet",
            annihilation_order=("upper", "lower"),
            reverse_indices=True,
            production_transform={
                "kind": "external_field_transpose",
                "coordinate_permutation": [1, 0],
                "production_index_order": ["upper", "lower"],
            },
            alternative_embeddings=(
                {
                    "embedding_id": "rank_three_antiquark_flow",
                    "index_order": ["upper", "upper", "upper"],
                    "symmetry": "antisymmetric_first_pair",
                    "relation": {
                        "kind": "levi_civita_embedding",
                        "formula": "Bbar_T[a,b,c]=epsilon[a,b,m] Bbar_T[c,m]",
                    },
                },
            ),
        ),
        "Bbar_D_decuplet": _light_antibaryon_entry(
            "Bbar_D_decuplet",
            "light_antibaryon_decuplet",
            "B_D_decuplet",
            annihilation_order=("lower", "lower", "lower"),
            reverse_indices=False,
            production_transform={
                "kind": "representation_dual_transpose",
                "coordinate_permutation": [0, 1, 2],
                "production_index_order": ["upper", "upper", "upper"],
            },
            alternative_embeddings=(),
        ),
    }
)


_REGISTRY_ENTRY_KEYS = {
    "schema",
    "registry_key",
    "hadron_kind",
    "multiplet_family",
    "representation_content",
    "annihilation_tensor",
    "production_transform",
    "components",
    "alternative_embeddings",
    "mixing_basis",
    "source_convention",
}
_COMPONENT_KEYS = {"component_id", "latex", "canonical_identity", "entries"}
_COMPONENT_IDENTITY_KEYS = {
    "schema",
    "canonical_component_id",
    "component_id",
    "conjugate_component_id",
    "particle_assignment",
    "charge",
    "baryon_number",
    "strangeness",
    "charm",
    "bottomness",
    "net_flavor",
}
_NET_FLAVOR_KEYS = {"u", "d", "s", "c", "b"}
_SPARSE_ENTRY_KEYS = {"indices", "coefficient"}


def _validate_component_identity(value: object, *, component_id: str, path: str) -> None:
    identity = value
    if not isinstance(identity, Mapping) or set(identity) != _COMPONENT_IDENTITY_KEYS:
        raise ValueError(f"{path}.canonical_identity has unknown or missing keys")
    if identity.get("schema") != COMPONENT_IDENTITY_SCHEMA:
        raise ValueError(f"{path}.canonical_identity has an unsupported schema")
    if identity.get("component_id") != component_id:
        raise ValueError(f"{path}.canonical_identity.component_id must match component_id")
    if identity.get("canonical_component_id") != f"component:{component_id}":
        raise ValueError(f"{path}.canonical_identity has a noncanonical ID")
    assignment = identity.get("particle_assignment")
    if assignment not in {"particle", "antiparticle", "self_conjugate"}:
        raise ValueError(f"{path}.canonical_identity.particle_assignment is unsupported")
    conjugate = identity.get("conjugate_component_id")
    if conjugate is not None and (not isinstance(conjugate, str) or not conjugate):
        raise ValueError(f"{path}.canonical_identity.conjugate_component_id is invalid")
    for key in ("charge", "baryon_number", "strangeness", "charm", "bottomness"):
        if isinstance(identity.get(key), bool) or not isinstance(identity.get(key), int):
            raise ValueError(f"{path}.canonical_identity.{key} must be an integer")
    net = identity.get("net_flavor")
    if not isinstance(net, Mapping) or set(net) != _NET_FLAVOR_KEYS:
        raise ValueError(f"{path}.canonical_identity.net_flavor must be closed")
    if any(isinstance(value, bool) or not isinstance(value, int) for value in net.values()):
        raise ValueError(f"{path}.canonical_identity.net_flavor must be integral")
    expected = _COMPONENT_IDENTITIES.get(component_id)
    if expected is None or identity != expected:
        raise ValueError(f"{path}.canonical_identity does not match the authority table")


def _component_trace(
    component: Mapping[str, object], upper_position: int, lower_position: int
) -> Dict[str, object]:
    terms = []
    for entry in component["entries"]:
        indices = entry["indices"]
        if indices[upper_position] == indices[lower_position]:
            terms.append(entry["coefficient"])
    return exact_add(*terms)


def _validate_components(
    components: object,
    *,
    index_count: int,
    index_dimension: int,
    symmetry: str,
    traceless: bool,
    context: str,
) -> None:
    if not isinstance(components, list) or not components:
        raise ValueError(f"{context}.components must be a non-empty list")
    component_ids = set()
    for cindex, component in enumerate(components):
        path = f"{context}.components[{cindex}]"
        if not isinstance(component, Mapping) or set(component) != _COMPONENT_KEYS:
            raise ValueError(f"{path} has unknown or missing keys")
        component_id = component["component_id"]
        if not isinstance(component_id, str) or not component_id:
            raise ValueError(f"{path}.component_id must be a non-empty string")
        if component_id in component_ids:
            raise ValueError(f"{context} has duplicate component_id {component_id!r}")
        component_ids.add(component_id)
        _validate_component_identity(
            component["canonical_identity"], component_id=component_id, path=path
        )
        if not isinstance(component["latex"], str) or not component["latex"]:
            raise ValueError(f"{path}.latex must be a non-empty string")
        entries = component["entries"]
        if not isinstance(entries, list) or not entries:
            raise ValueError(f"{path}.entries must be a non-empty list")
        seen_indices = set()
        for eindex, entry in enumerate(entries):
            epath = f"{path}.entries[{eindex}]"
            if not isinstance(entry, Mapping) or set(entry) != _SPARSE_ENTRY_KEYS:
                raise ValueError(f"{epath} has unknown or missing keys")
            indices = entry["indices"]
            if (
                not isinstance(indices, list)
                or len(indices) != index_count
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or value < 1
                    or value > index_dimension
                    for value in indices
                )
            ):
                raise ValueError(f"{epath}.indices are outside the declared tensor")
            coordinate = tuple(indices)
            if coordinate in seen_indices:
                raise ValueError(f"{path} has a duplicate sparse tensor coordinate")
            seen_indices.add(coordinate)
            if symmetry == "fully_symmetric" and list(indices) != sorted(indices):
                raise ValueError(
                    f"{epath}.indices must be the canonical sorted representative"
                )
            coefficient = entry["coefficient"]
            if not isinstance(coefficient, Mapping):
                raise ValueError(f"{epath}.coefficient must be an exact AST")
            normalized = normalize_exact_ast(coefficient)
            if normalized != coefficient:
                raise ValueError(f"{epath}.coefficient is not canonical")
        if traceless:
            trace = _component_trace(component, 0, 1)
            if trace != exact_rat(0):
                raise ValueError(f"{path} violates the declared traceless constraint")


def validate_component_registry(entry: Mapping[str, object]) -> None:
    """Fail closed unless one registry entry is exact and internally consistent."""

    if not isinstance(entry, Mapping) or set(entry) != _REGISTRY_ENTRY_KEYS:
        raise ValueError("component registry entry has unknown or missing keys")
    if entry.get("schema") != REGISTRY_ENTRY_SCHEMA:
        raise ValueError("component registry entry has an unsupported schema")
    registry_key = entry.get("registry_key")
    if not isinstance(registry_key, str) or not registry_key:
        raise ValueError("component registry key must be a non-empty string")
    if entry.get("hadron_kind") not in {"baryon", "meson"}:
        raise ValueError(f"{registry_key}.hadron_kind is unsupported")
    tensor = entry.get("annihilation_tensor")
    if not isinstance(tensor, Mapping):
        raise ValueError(f"{registry_key}.annihilation_tensor must be an object")
    required_tensor_keys = {
        "index_order",
        "index_origin",
        "index_dimension",
        "symmetry",
        "traceless",
    }
    if set(tensor) != required_tensor_keys:
        raise ValueError(
            f"{registry_key}.annihilation_tensor has unknown or missing keys"
        )
    index_order = tensor["index_order"]
    if not isinstance(index_order, list) or not index_order:
        raise ValueError(f"{registry_key}.index_order must be a non-empty list")
    if any(value not in {"upper", "lower"} for value in index_order):
        raise ValueError(f"{registry_key}.index_order has invalid variance")
    if tensor["index_origin"] != 1 or tensor["index_dimension"] != 3:
        raise ValueError(f"{registry_key} must use one-based SU(3) indices")
    if not isinstance(tensor["traceless"], bool):
        raise ValueError(f"{registry_key}.traceless must be a boolean")
    _validate_components(
        entry.get("components"),
        index_count=len(index_order),
        index_dimension=3,
        symmetry=str(tensor["symmetry"]),
        traceless=bool(tensor["traceless"]),
        context=registry_key,
    )
    alternatives = entry.get("alternative_embeddings")
    if not isinstance(alternatives, list):
        raise ValueError(f"{registry_key}.alternative_embeddings must be a list")
    for aindex, alternative in enumerate(alternatives):
        if not isinstance(alternative, Mapping):
            raise ValueError(
                f"{registry_key}.alternative_embeddings[{aindex}] must be an object"
            )
        if "components" not in alternative:
            continue
        alt_order = alternative.get("index_order")
        if not isinstance(alt_order, list) or not alt_order:
            raise ValueError(
                f"{registry_key}.alternative_embeddings[{aindex}] has no index order"
            )
        _validate_components(
            alternative["components"],
            index_count=len(alt_order),
            index_dimension=3,
            symmetry=str(alternative.get("symmetry", "none")),
            traceless=False,
            context=f"{registry_key}.alternative_embeddings[{aindex}]",
        )
        dual_relation = alternative.get("dual_relation")
        if isinstance(dual_relation, Mapping) and "coefficient" in dual_relation:
            coefficient = dual_relation["coefficient"]
            if (
                not isinstance(coefficient, Mapping)
                or normalize_exact_ast(coefficient) != coefficient
            ):
                raise ValueError(
                    f"{registry_key}.alternative_embeddings[{aindex}] "
                    "has a noncanonical dual coefficient"
                )


def component_registry_fingerprint(entry: Mapping[str, object]) -> str:
    validate_component_registry(entry)
    return sha256(_canonical_json(entry).encode("ascii")).hexdigest()


for _registry_entry in REGISTRY.values():
    validate_component_registry(_registry_entry)


def get_component_registry_entry(registry_key: str) -> Dict[str, object]:
    if registry_key not in REGISTRY:
        raise KeyError(f"unknown component registry key {registry_key!r}")
    return copy.deepcopy(REGISTRY[registry_key])


def registered_component_ids() -> tuple[str, ...]:
    """Every component id that has a canonical identity, including unlisted conjugates."""

    return tuple(_COMPONENT_IDENTITIES)


def charge_conjugate_component_id(component_id: object) -> str | None:
    """Return the charge-conjugate component id of one canonical identity, if any."""

    identity = _COMPONENT_IDENTITIES.get(str(component_id).removeprefix("component:"))
    conjugate = identity.get("conjugate_component_id") if identity else None
    return None if conjugate is None else f"component:{conjugate}"


def get_component_identity(
    registry_key: str, component_id: str
) -> Dict[str, object]:
    """Return the canonical identity bound to one registered component."""

    entry = REGISTRY.get(registry_key)
    if entry is None:
        raise KeyError(f"unknown component registry key {registry_key!r}")
    matches = [
        component
        for component in entry["components"]
        if component.get("component_id") == component_id
    ]
    if len(matches) != 1:
        raise KeyError(
            f"registry {registry_key!r} has no unique component {component_id!r}"
        )
    return copy.deepcopy(matches[0]["canonical_identity"])


def _multiplet_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _dynkin_pair(value: object) -> Tuple[int, int] | None:
    if isinstance(value, Mapping):
        raw = (value.get("p"), value.get("q"))
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        raw = (value[0], value[1])
    else:
        return None
    if any(isinstance(item, bool) or not isinstance(item, int) for item in raw):
        return None
    return int(raw[0]), int(raw[1])


# Multiplet families and their documented input aliases.  The registry keys
# are the canonical public ``multiplet`` values; every other spelling is an
# input convenience compared after ``_multiplet_key`` normalization.  A
# heavy-flavored family is completed by its unique typed heavy valence slot,
# i.e. by the pair (heavy flavor, quark).  Parents contain the decaying heavy
# quark (D = c qbar, Bbar = b qbar, heavy baryons); a heavy antiquark never
# completes a family because anti-heavy decays are charge-conjugate processes,
# which are never targets.  The short aliases ``bc`` and ``bb`` denote the
# charmed and bottom antitriplet baryons and are never reused for mesons.
MULTIPLET_FAMILIES: Dict[str, Dict[str, object]] = {
    "heavy_antitriplet_baryon": {
        "hadron_kind": "baryon",
        "representation": (0, 1),
        "valence_symmetry": "antisymmetric_pair",
        "registry_keys": {("c", "quark"): "B_c_bar3", ("b", "quark"): "B_b_bar3"},
    },
    "heavy_sextet_baryon": {
        "hadron_kind": "baryon",
        "representation": (2, 0),
        "valence_symmetry": "symmetric_pair",
        "registry_keys": {("c", "quark"): "B_c_6", ("b", "quark"): "B_b_6"},
    },
    "heavy_antitriplet_meson": {
        "hadron_kind": "meson",
        "representation": (0, 1),
        "valence_symmetry": "none",
        "registry_keys": {
            ("c", "quark"): "D_meson_bar3",
            ("b", "quark"): "Bbar_meson_bar3",
        },
    },
    "light_baryon_octet": {
        "hadron_kind": "baryon",
        "representation": (1, 1),
        "valence_symmetry": "antisymmetric_pair",
        "registry_keys": {None: "B_n_octet"},
    },
    "light_baryon_decuplet": {
        "hadron_kind": "baryon",
        "representation": (3, 0),
        "valence_symmetry": "fully_symmetric",
        "registry_keys": {None: "B_D_decuplet"},
    },
    "light_antibaryon_octet": {
        "hadron_kind": "baryon",
        "representation": (1, 1),
        "valence_symmetry": "antisymmetric_pair",
        "registry_keys": {None: "Bbar_n_octet"},
    },
    "light_antibaryon_decuplet": {
        "hadron_kind": "baryon",
        "representation": (0, 3),
        "valence_symmetry": "fully_symmetric",
        "registry_keys": {None: "Bbar_D_decuplet"},
    },
    "light_pseudoscalar_meson": {
        "hadron_kind": "meson",
        "representation": (1, 1),
        "valence_symmetry": "none",
        "registry_keys": {"octet": "P8", "nonet": "P_nonet"},
    },
    "light_vector_meson": {
        "hadron_kind": "meson",
        "representation": (1, 1),
        "valence_symmetry": "none",
        "registry_keys": {"octet": "V8", "nonet": "V_nonet"},
    },
    "light_scalar_meson": {
        "hadron_kind": "meson",
        "representation": (1, 1),
        "valence_symmetry": "none",
        "registry_keys": {"nonet": "S_nonet", "tetraquark_nonet": "S_nonet_4q"},
    },
    "heavy_scalar_meson": {
        "hadron_kind": "meson",
        "representation": (1, 1),
        "valence_symmetry": "none",
        "registry_keys": {"nonet": "Sh_nonet", "tetraquark_nonet": "Sh_nonet_4q"},
    },
}

# alias key -> (family, heavy flavors the alias admits)
MULTIPLET_ALIASES: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    **{key: ("heavy_antitriplet_baryon", ("c",)) for key in ("bcbar3", "bc", "bcbaryonbar3")},
    **{key: ("heavy_antitriplet_baryon", ("b",)) for key in ("bbbar3", "bb", "bbbaryonbar3")},
    "hbaryonqbar3": ("heavy_antitriplet_baryon", ("c", "b")),
    **{key: ("heavy_sextet_baryon", ("c",)) for key in ("bc6", "bcbaryon6")},
    **{key: ("heavy_sextet_baryon", ("b",)) for key in ("bb6", "bbbaryon6")},
    "hbaryonq6": ("heavy_sextet_baryon", ("c", "b")),
    "dmesonbar3": ("heavy_antitriplet_meson", ("c",)),
    "bbarmesonbar3": ("heavy_antitriplet_meson", ("b",)),
    "hmesonqbar3": ("heavy_antitriplet_meson", ("c", "b")),
    **{key: ("light_baryon_octet", ()) for key in ("bnoctet", "bn", "lightbaryon8")},
    **{key: ("light_baryon_decuplet", ()) for key in ("bddecuplet", "bd", "lightbaryon10")},
    **{
        key: ("light_antibaryon_octet", ())
        for key in ("bbarnoctet", "bbarn", "lightantibaryon8")
    },
    **{
        key: ("light_antibaryon_decuplet", ())
        for key in ("bbarddecuplet", "lightantibaryon10")
    },
    **{key: ("light_pseudoscalar_meson", ()) for key in ("p", "p8", "pnonet")},
    **{key: ("light_vector_meson", ()) for key in ("v", "v8", "vnonet")},
    **{key: ("light_scalar_meson", ()) for key in ("snonet", "snonet4q")},
    **{key: ("heavy_scalar_meson", ()) for key in ("shnonet", "shnonet4q")},
}


def _validate_multiplet_aliases() -> None:
    for registry_key in REGISTRY:
        alias = MULTIPLET_ALIASES.get(_multiplet_key(registry_key))
        if alias is None:
            raise ValueError(f"registry key {registry_key!r} has no multiplet alias")
        family = MULTIPLET_FAMILIES[alias[0]]
        if registry_key not in family["registry_keys"].values():
            raise ValueError(f"registry key {registry_key!r} is outside its alias family")
        entry = REGISTRY[registry_key]
        if entry["hadron_kind"] != family["hadron_kind"] or {
            "p": family["representation"][0],
            "q": family["representation"][1],
        } != entry["representation_content"][0]:
            raise ValueError(f"registry key {registry_key!r} disagrees with its family")
    for alias, (family, flavors) in MULTIPLET_ALIASES.items():
        keyed = {
            key[0]
            for key in MULTIPLET_FAMILIES[family]["registry_keys"]
            if isinstance(key, tuple)
        }
        if not set(flavors) <= keyed or bool(flavors) != bool(keyed):
            raise ValueError(f"multiplet alias {alias!r} admits an unregistered heavy flavor")


_validate_multiplet_aliases()


def multiplet_alias_traits(multiplet: object) -> Dict[str, object] | None:
    """Return the documented family traits of one multiplet alias, or None.

    The traits describe the family (hadron kind, annihilation Dynkin label and
    valence-pair symmetry); they are input conveniences that an explicit
    ``(p,q)`` representation always overrides.
    """

    key = _multiplet_key(multiplet)
    alias = MULTIPLET_ALIASES.get(key)
    if alias is None:
        return None
    family_name, heavy_flavors = alias
    family = MULTIPLET_FAMILIES[family_name]
    return {
        "alias_key": key,
        "family": family_name,
        "hadron_kind": family["hadron_kind"],
        "representation": tuple(family["representation"]),
        "valence_symmetry": family["valence_symmetry"],
        "heavy_flavors": tuple(heavy_flavors),
    }


def resolve_component_registry_key(particle: Mapping[str, object]) -> str | None:
    """Resolve a documented registry without dispatching on a decay channel.

    The multiplet alias fixes the family; a heavy-flavored family is completed
    by exactly one typed heavy valence slot (flavor and quark/antiquark kind),
    and a light family admits no heavy valence slot.  An explicit Dynkin label
    must agree with the family.  Any mismatch returns None (no registry).
    """

    alias = MULTIPLET_ALIASES.get(_multiplet_key(particle.get("multiplet")))
    if alias is None:
        return None
    family_name, admitted_flavors = alias
    family = MULTIPLET_FAMILIES[family_name]
    representation = _dynkin_pair(
        particle.get("representation", particle.get("irrep"))
    )
    if representation is not None and representation != family["representation"]:
        return None
    heavy_slots = [
        (str(slot.get("flavor")), str(slot.get("kind")))
        for slot in particle.get("slots", [])
        if isinstance(slot, Mapping) and bool(slot.get("heavy"))
    ]
    members = family["registry_keys"]
    if admitted_flavors:
        if len(heavy_slots) != 1 or heavy_slots[0][0] not in admitted_flavors:
            return None
        return members.get(heavy_slots[0])
    if heavy_slots:
        return None
    if None in members:
        return str(members[None])
    if "tetraquark_nonet" in members:  # a scalar nonet: q qbar (two light slots) or [qq][qbar qbar] (four)
        light = [slot for slot in particle.get("slots", []) if isinstance(slot, Mapping)]
        return str(members["tetraquark_nonet" if len(light) == 4 else "nonet"])
    multiplet = _multiplet_key(particle.get("multiplet"))
    octet_only = bool(
        multiplet in {"p8", "v8"}
        or particle.get("octet_only")
        or particle.get("traceless")
    )
    return str(members["octet" if octet_only else "nonet"])


def _component_representation_traits(
    particle: Mapping[str, object],
) -> Dict[str, object]:
    """Return registry-backed hadron and SU(3) traits without name dispatch."""

    reference = particle.get("component_registry_ref")
    registry_key = (
        str(reference.get("registry_key"))
        if isinstance(reference, Mapping)
        else resolve_component_registry_key(particle)
    )
    entry = REGISTRY.get(registry_key)
    if entry is not None:
        return {
            "registry_key": registry_key,
            "hadron_kind": entry["hadron_kind"],
            "representation_content": copy.deepcopy(
                entry["representation_content"]
            ),
            "registry_backed": True,
        }
    dynkin = _dynkin_pair(
        particle.get("representation", particle.get("irrep"))
    )
    color_tensor = particle.get("color_tensor")
    color_kind = (
        str(color_tensor.get("kind", ""))
        if isinstance(color_tensor, Mapping)
        else ""
    )
    return {
        "registry_key": None,
        "hadron_kind": (
            "baryon"
            if color_kind in {"epsilon", "epsilon_bar"}
            else "meson"
            if color_kind == "delta"
            else "other"
        ),
        "representation_content": (
            [{"p": dynkin[0], "q": dynkin[1]}]
            if dynkin is not None
            else []
        ),
        "registry_backed": False,
    }


def attach_component_registry(
    initial: Sequence[MutableMapping[str, object]],
    final: Sequence[MutableMapping[str, object]],
) -> Dict[str, object]:
    """Attach deterministic registry references and return a process bundle."""

    bindings = []
    entries: Dict[str, Dict[str, object]] = {}
    for stage, particles in (("initial", initial), ("final", final)):
        for slot_position, particle in enumerate(particles):
            registry_key = resolve_component_registry_key(particle)
            if registry_key is None:
                continue
            entry = get_component_registry_entry(registry_key)
            fingerprint = component_registry_fingerprint(entry)
            reference = {
                "registry_key": registry_key,
                "fingerprint": fingerprint,
            }
            particle["component_registry_ref"] = copy.deepcopy(reference)
            raw_component_id = particle.get("component_id")
            component_identity = (
                get_component_identity(registry_key, str(raw_component_id))
                if raw_component_id is not None
                else None
            )
            entries.setdefault(
                registry_key,
                {
                    "fingerprint": fingerprint,
                    "entry": entry,
                },
            )
            bindings.append(
                {
                    "stage": stage,
                    "slot_position": slot_position,
                    "particle_id": str(particle.get("id", "")),
                    "multiplet_component_id": (
                        str(raw_component_id) if raw_component_id is not None else None
                    ),
                    "canonical_component_id": (
                        str(component_identity["canonical_component_id"])
                        if component_identity is not None
                        else None
                    ),
                    "particle_assignment": (
                        str(component_identity["particle_assignment"])
                        if component_identity is not None
                        else "component_deferred"
                    ),
                    "quantum_numbers": (
                        {
                            key: component_identity[key]
                            for key in (
                                "charge",
                                "baryon_number",
                                "strangeness",
                                "charm",
                                "bottomness",
                            )
                        }
                        if component_identity is not None
                        else {
                            "charge": None,
                            "baryon_number": None,
                            "strangeness": None,
                            "charm": None,
                            "bottomness": None,
                        }
                    ),
                    "net_flavor": (
                        copy.deepcopy(component_identity["net_flavor"])
                        if component_identity is not None
                        else {key: None for key in ("u", "d", "s", "c", "b")}
                    ),
                    "identity_resolution": (
                        "resolved_component"
                        if component_identity is not None
                        else "deferred_to_component_expansion"
                    ),
                    **reference,
                }
            )
    bindings.sort(
        key=lambda item: (
            0 if item["stage"] == "initial" else 1,
            int(item["slot_position"]),
            str(item["particle_id"]),
            str(item["registry_key"]),
        )
    )
    ordered_entries = {key: entries[key] for key in sorted(entries)}
    payload = {
        "schema": REGISTRY_BUNDLE_SCHEMA,
        "component_identity_schema": COMPONENT_IDENTITY_SCHEMA,
        "entries": ordered_entries,
        "bindings": bindings,
    }
    payload["fingerprint"] = sha256(
        _canonical_json(payload).encode("ascii")
    ).hexdigest()
    return payload
