"""This module is used to anonymize the resume text and structured resume"""

import re
from typing import Any, Dict

from presidio_analyzer import Pattern, PatternRecognizer
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

from config.constants import DUMMY_PERSONAL_INFO_FEMALE, DUMMY_PERSONAL_INFO_MALE

# Placeholder used in the structured resume for missing values
NO_INFO = "No info"
# Profile URL prefixes (without protocol and "www.") that precede the username
PROFILE_URL_BASES = {"github": "github.com/", "linkedin": "linkedin.com/in/"}


def profile_username(url: str, key: str) -> str | None:
    """Extract the username from a GitHub/LinkedIn profile URL"""
    match = re.search(rf"{re.escape(PROFILE_URL_BASES[key])}([^\s/?#]+)", url)
    return match.group(1) if match else None


def profile_url_pattern(key: str, username: str) -> str:
    """Match a profile URL prefix while keeping repo paths and trailing punctuation"""
    return (
        rf"(?:https?://)?(?:www\.)?{re.escape(PROFILE_URL_BASES[key])}"
        rf"{re.escape(username)}(?![\w%-])"
    )


class ResumeAnonymizer:
    def __init__(self, resume_structured: Dict[str, Any]):
        self.resume_anonymized = resume_structured.copy()
        self.personal_information = resume_structured["personal_information"].copy()

    def real_value(self, key: str) -> Any:
        """Return the real personal information value, or None if it's missing"""
        value = self.personal_information.get(key)
        if not value or value == NO_INFO:
            return None
        return value

    def anonymize_personal_information(self) -> None:
        """Anonymize personal information by replacing them with dummy data"""
        gender = self.resume_anonymized["personal_information"].get("gender")
        if gender.lower() == "female":
            dummy_pesonal_info = DUMMY_PERSONAL_INFO_FEMALE
        else:
            dummy_pesonal_info = DUMMY_PERSONAL_INFO_MALE
        # anonymize the "personal information" fields
        for key, value in dummy_pesonal_info.items():
            if self.real_value(key):
                self.resume_anonymized["personal_information"][key] = value

    def anonymize_text(self, input_text: str) -> str:
        """Replace known personal details in resume text using Presidio"""
        gender = self.resume_anonymized["personal_information"].get("gender")
        dummy_info = (
            DUMMY_PERSONAL_INFO_FEMALE if gender.lower() == "female" else DUMMY_PERSONAL_INFO_MALE
        )
        results = []
        operators = {}
        for key, replacement in dummy_info.items():
            real_value = self.real_value(key)
            if not real_value or key == "last_name_2":
                continue

            flags = 0
            if key in PROFILE_URL_BASES:
                username = profile_username(real_value, key)
                if not username:
                    continue
                pattern = profile_url_pattern(key, username)
                flags = re.IGNORECASE
            elif "github" in real_value:
                continue
            elif key == "phone":
                phone = "".join(real_value.split())
                if not phone:
                    continue
                pattern = r"\s*".join(re.escape(character) for character in phone)
            else:
                pattern = rf"\b{re.escape(real_value)}\b"

            recognizer = PatternRecognizer(
                supported_entity=key,
                patterns=[Pattern(name=key, regex=pattern, score=1.0)],
                global_regex_flags=flags,
            )
            results.extend(recognizer.analyze(input_text, entities=[key]))
            operators[key] = OperatorConfig("replace", {"new_value": replacement})

        anonymized = AnonymizerEngine().anonymize(
            text=input_text,
            analyzer_results=results,
            operators=operators,
            merge_entities_with_spaces=False,
        )
        return anonymized.text

    def deanonymize_text(self, input_text: str) -> str:
        """Deanonymize the personal information in the input_text"""
        gender = self.resume_anonymized["personal_information"].get("gender")
        output_text = input_text
        if gender.lower() == "female":
            dummy_pesonal_info = DUMMY_PERSONAL_INFO_FEMALE
        else:
            dummy_pesonal_info = DUMMY_PERSONAL_INFO_MALE
        for key, value_to_replace in dummy_pesonal_info.items():
            if key in PROFILE_URL_BASES:
                real_url = self.real_value(key)
                username = profile_username(real_url, key) if real_url else None
                if username:
                    output_text = re.sub(
                        profile_url_pattern(key, profile_username(value_to_replace, key)),
                        f"https://{PROFILE_URL_BASES[key]}{username}",
                        output_text,
                        flags=re.IGNORECASE,
                    )
            else:
                if "github" in value_to_replace or "linkedin" in value_to_replace:
                    continue
                # LLM sometimes hallucinates and gives the wrong last name
                # this code is added to fix this bug
                if key in ["last_name_2"]:
                    key_ = "last_name"
                else:
                    key_ = key
                if not self.personal_information.get(key_):
                    continue
                value = self.personal_information[key_]
                value_to_replace_escaped = re.escape(value_to_replace)
                if key_ in ["phone", "phone_code"]:
                    output_text = re.sub(rf"{value_to_replace_escaped}", value, output_text)
                else:
                    output_text = re.sub(rf"\b{value_to_replace_escaped}\b", value, output_text)
        return output_text


if __name__ == "__main__":
    resume_text = """Hello, my name is John Doe and my phone number is 9991234567 and my phone code is +7.
    My full phone number is +79991234567.
    My email is john.doe@example.com. My LinkedIn is https://linkedin.com/in/johndoe.
    My GitHub is https://github.com/johndoe. My zip code is 123456.
    My address is 322 Fleet Street. My city is Galway. My country is Ireland.
    My date of birth is 01.01.1990.
    My gender is male."""
    resume_structured = {
        "personal_information": {
            "name": "John Doe",
            "phone": "9991234567",
            "phone_code": "+7",
            "email": "john.doe@example.com",
            "linkedin": "https://linkedin.com/in/johndoe",
            "github": "https://github.com/johndoe",
            "zip_code": "123456",
            "address": "322 Fleet Street",
            "city": "Galway",
            "country": "Ireland",
            "date_of_birth": "01.01.1990",
            "gender": "male",
        },
    }
    resume_anonymizer = ResumeAnonymizer(resume_structured)
    resume_anonymizer.anonymize_personal_information()
    anonymized_resume_text = resume_anonymizer.anonymize_text(resume_text)
    deanonymized_resume_text = resume_anonymizer.deanonymize_text(anonymized_resume_text)

    print(f"Anonymized resume text: {anonymized_resume_text}")
    print(f"Deanonymized resume text: {deanonymized_resume_text}")
