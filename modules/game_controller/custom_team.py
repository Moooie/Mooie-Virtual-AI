"""Validasi komposisi tim dari LLM.

Modul ini tidak menebak peran karakter, tidak menyediakan preset default,
dan tidak menyusun rotasi sendiri. LLM mengirim data tim secara eksplisit;
nilai yang tidak lengkap atau tidak valid ditolak.
"""

import json
from dataclasses import dataclass
from typing import Any, Optional, Tuple


ALLOWED_ROLES = {"setup", "buffer", "sub_dps", "main_dps", "healer"}


@dataclass(frozen=True)
class TeamComposition:
    """Komposisi tim yang seluruh isinya berasal dari LLM."""

    team_name: str
    characters: Tuple[str, ...]
    roles: Tuple[str, ...]


class CustomTeamBuilder:
    """Validator data tim LLM tanpa inferensi peran atau aksi bawaan."""

    @staticmethod
    def from_llm_json(payload: Any) -> Optional[TeamComposition]:
        """Mengubah JSON/dict LLM menjadi TeamComposition, atau None jika tidak valid."""
        team, error = CustomTeamBuilder.validate_llm_json(payload)
        if error is not None:
            return None
        return team

    @staticmethod
    def validate_llm_json(payload: Any) -> Tuple[Optional[TeamComposition], Optional[str]]:
        """Memvalidasi payload tim LLM dan mengembalikan (komposisi, pesan_error)."""
        data = payload
        if isinstance(payload, str):
            try:
                data = json.loads(payload)
            except (TypeError, ValueError) as e:
                return None, f"JSON tim tidak valid: {e}"

        if not isinstance(data, dict):
            return None, "Data tim harus berupa objek JSON."

        team_name = data.get("team_name")
        characters = data.get("characters")
        roles = data.get("roles")

        if not isinstance(team_name, str) or not team_name.strip():
            return None, "Field 'team_name' wajib diisi."
        if not isinstance(characters, list) or len(characters) != 4:
            return None, "Field 'characters' wajib berisi tepat empat nama karakter."
        if not isinstance(roles, list) or len(roles) != 4:
            return None, "Field 'roles' wajib berisi tepat empat peran."

        clean_characters = []
        for name in characters:
            if not isinstance(name, str) or not name.strip():
                return None, "Setiap nama karakter wajib berupa teks yang tidak kosong."
            clean_characters.append(name.strip())

        clean_roles = []
        for role in roles:
            if not isinstance(role, str) or role.strip().lower() not in ALLOWED_ROLES:
                return None, (
                    "Peran tidak valid. LLM wajib memilih peran dari daftar yang tersedia."
                )
            clean_roles.append(role.strip().lower())

        return (
            TeamComposition(
                team_name=team_name.strip(),
                characters=tuple(clean_characters),
                roles=tuple(clean_roles),
            ),
            None,
        )
