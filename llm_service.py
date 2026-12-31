"""
LLM integration (Hugging Face + OpenAI-compatible fallback).
"""

import logging
import os
import re
from typing import Dict, List, Tuple

import requests

logger = logging.getLogger(__name__)

HF_API_TOKEN = os.getenv("HF_API_TOKEN", "")
HF_MODEL_ID = os.getenv("HF_MODEL_ID", "mistralai/Mistral-7B-Instruct-v0.2")
HF_API_URL = f"https://api-inference.huggingface.co/models/{HF_MODEL_ID}"

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
TRANSLATION_MODE = os.getenv("TRANSLATION_MODE", "hybrid").strip().lower()

SYSTEM_PROMPT = """You are NyayaMithra, an AI legal assistant specialising in Indian law.
Your role is to help ordinary citizens understand their legal rights and options.

Guidelines:
- Answer clearly and simply. Avoid legal jargon.
- Always cite the specific Act and Section where possible.
- Include punishment and fine details where available from the provided legal context.
- Provide practical next steps.
- If uncertain, say so and recommend consulting a lawyer.
- Keep answers concise (3-5 paragraphs).
- Respond in the requested language.

You provide legal information, not legal advice.
"""

LANGUAGE_TO_CODE = {
    "English": "en",
    "Assamese": "as",
    "Bengali": "bn",
    "Bodo": "brx",
    "Dogri": "doi",
    "Gujarati": "gu",
    "Hindi": "hi",
    "Kannada": "kn",
    "Kashmiri": "ks",
    "Konkani": "kok",
    "Maithili": "mai",
    "Malayalam": "ml",
    "Manipuri": "mni",
    "Marathi": "mr",
    "Nepali": "ne",
    "Odia": "or",
    "Punjabi": "pa",
    "Sanskrit": "sa",
    "Santali": "sat",
    "Sindhi": "sd",
    "Tamil": "ta",
    "Telugu": "te",
    "Urdu": "ur",
}

# map common ISO codes to human-friendly labels used in LLM prompts
CODE_TO_LABEL = {
    "en": "English",
    "hi": "Hindi",
    "bn": "Bengali",
    "gu": "Gujarati",
    "kn": "Kannada",
    "ml": "Malayalam",
    "mr": "Marathi",
    "ne": "Nepali",
    "or": "Odia",
    "pa": "Punjabi",
    "ta": "Tamil",
    "te": "Telugu",
    "ur": "Urdu",
    "as": "Assamese",
    "sd": "Sindhi",
    "sa": "Sanskrit",
    "kok": "Konkani",
    "brx": "Bodo",
    "doi": "Dogri",
    "mai": "Maithili",
    "mni": "Manipuri",
    "ks": "Kashmiri",
    "sat": "Santali",
    # fallback label for unknown codes
    "default": "English",
}

SCRIPT_RANGES = {
    "as": ((0x0980, 0x09FF),),
    "bn": ((0x0980, 0x09FF),),
    "brx": ((0x0900, 0x097F),),
    "doi": ((0x0900, 0x097F),),
    "gu": ((0x0A80, 0x0AFF),),
    "hi": ((0x0900, 0x097F),),
    "kn": ((0x0C80, 0x0CFF),),
    "ks": ((0x0600, 0x06FF), (0x0900, 0x097F)),
    "kok": ((0x0900, 0x097F),),
    "mai": ((0x0900, 0x097F),),
    "ml": ((0x0D00, 0x0D7F),),
    "mni": ((0xABC0, 0xABFF), (0x0980, 0x09FF)),
    "mr": ((0x0900, 0x097F),),
    "ne": ((0x0900, 0x097F),),
    "or": ((0x0B00, 0x0B7F),),
    "pa": ((0x0A00, 0x0A7F),),
    "sa": ((0x0900, 0x097F),),
    "sat": ((0x1C50, 0x1C7F), (0x0900, 0x097F)),
    "sd": ((0x0600, 0x06FF), (0x0900, 0x097F)),
    "ta": ((0x0B80, 0x0BFF),),
    "te": ((0x0C00, 0x0C7F),),
    "ur": ((0x0600, 0x06FF),),
}


PENALTY_GUIDE = {
    "Bharatiya Nyaya Sanhita, 2023": [
        "BNS Section 103 (murder): punishment may extend to death or imprisonment for life, and fine.",
        "BNS theft provisions (commonly cited in Sections 303-310 range): punishment and fine depend on type/value/circumstances of theft.",
    ],
    "Indian Penal Code, 1860": [
        "IPC Section 300 defines murder; punishment is generally under IPC Section 302: death or life imprisonment, and fine.",
        "IPC Section 378 defines theft; punishment is generally under IPC Section 379: imprisonment up to 3 years, or fine, or both.",
    ],
    "Bharatiya Nagarik Suraksha Sanhita, 2023": [
        "BNSS is primarily procedural; punishments are mainly defined in substantive criminal law (BNS/special Acts).",
    ],
    "Bharatiya Sakshya Adhiniyam, 2023": [
        "BSA is evidentiary; punishments and fines are generally provided under BNS/other substantive laws.",
    ],
    "Consumer Protection Act, 2019": [
        "Consumer forums mainly grant compensation/refund/replacement and corrective directions; statutory penalties vary by contravention and section.",
    ],
    "Industrial Disputes Act, 1947": [
        "Wrongful retrenchment can trigger reinstatement/back wages/compensation; penal consequences depend on specific section violations.",
    ],
    "Payment of Wages Act, 1936": [
        "Delayed/unpaid wages can attract recovery directions and statutory penalties depending on the violation.",
    ],
    "Minimum Wages Act, 1948": [
        "Non-payment of minimum wages can attract imprisonment and/or fine under the Act.",
    ],
    "Protection of Women from Domestic Violence Act, 2005": [
        "Breach of a protection order is punishable (typically imprisonment and/or fine) under the framework linked with criminal law.",
    ],
    "Sexual Harassment of Women at Workplace Act, 2013": [
        "Non-compliance by employer/committee can attract penalties under the Act and service rules.",
    ],
    "Right to Information Act, 2005": [
        "RTI penalty can be imposed on PIO (per-day monetary penalty up to statutory cap) for delay/refusal/mala fide conduct.",
    ],
    "Indian Contract Act, 1872": [
        "Contract Act is primarily civil; remedies are usually damages/compensation/specific relief, not criminal punishment unless other laws apply.",
    ],
    "Information Technology Act, 2000": [
        "IT Act Section 66: imprisonment up to 3 years or fine up to Rs 5 lakh, or both (subject to updates/amendments).",
        "IT Act Section 66C (identity theft): imprisonment up to 3 years and fine up to Rs 1 lakh.",
        "IT Act Section 66D (cheating by personation online): imprisonment up to 3 years and fine up to Rs 1 lakh.",
        "IT Act Section 67/67A: punishment and fine for publishing/transmitting obscene or sexually explicit material in electronic form.",
    ],
    "Companies Act, 2013": [
        "Companies Act Section 447 (fraud): stringent punishment including imprisonment and fine, depending on gravity/value and public-interest impact.",
        "Corporate compliance defaults under Companies Act can trigger penalties on company and officers in default under relevant sections.",
    ],
    "Limited Liability Partnership Act, 2008": [
        "LLP compliance defaults (filings/records) can attract monetary penalties on LLP and designated partners under applicable provisions.",
    ],
    "Insolvency and Bankruptcy Code, 2016": [
        "IBC is primarily a resolution/liquidation framework; non-compliance with process and fraudulent conduct can trigger penalties under IBC provisions.",
    ],
    "Foreign Exchange Management Act, 1999": [
        "FEMA contraventions are generally civil and can attract monetary penalties, adjudication, and possible compounding as per RBI/ED framework.",
    ],
    "SEBI Act, 1992": [
        "SEBI violations can attract monetary penalties, disgorgement, market bans/debarment, and prosecution for serious securities-law breaches.",
    ],
    "Competition Act, 2002": [
        "Competition law contraventions (cartel/abuse) can attract substantial turnover-linked penalties and cease-and-desist directions.",
    ],
    "Copyright Act, 1957": [
        "Copyright infringement can attract civil remedies and, in specified cases, criminal penalties including imprisonment and fine.",
    ],
    "Trade Marks Act, 1999": [
        "Trademark infringement/passing off can lead to injunction, damages/accounts of profits, and in certain offences imprisonment/fine.",
    ],
    "Patents Act, 1970": [
        "Patent disputes are primarily civil; typical remedies include injunction and damages/accounts of profits.",
    ],
    "Environment (Protection) Act, 1986": [
        "Environmental violations can attract imprisonment and fine, with enhanced consequences for continuing offences.",
    ],
    "Water (Prevention and Control of Pollution) Act, 1974": [
        "Water pollution non-compliance may attract prosecution, imprisonment and fines under applicable provisions.",
    ],
    "Air (Prevention and Control of Pollution) Act, 1981": [
        "Air pollution non-compliance may attract prosecution, imprisonment and fines under applicable provisions.",
    ],
    "Income-tax Act, 1961": [
        "Income-tax defaults can result in interest, monetary penalties, and prosecution for serious willful violations.",
    ],
    "Central Goods and Services Tax Act, 2017": [
        "GST non-compliance can trigger tax demand, interest, penalties, and prosecution for specified serious offences.",
    ],
    "Hindu Marriage Act, 1955": [
        "Family-law disputes are largely civil; courts typically grant declaratory, maintenance and matrimonial relief rather than criminal punishment.",
    ],
}


class TranslationUnavailableError(RuntimeError):
    """Raised when the requested response language cannot be produced."""


class LLMService:
    def __init__(self):
        self.use_hf = bool(HF_API_TOKEN)
        self.use_openai = bool(OPENAI_API_KEY)
        self.argos_translate = None
        self._init_offline_translation()
        logger.info("Translation: mode=%s", TRANSLATION_MODE)
        if self.use_hf:
            logger.info("LLM: Using Hugging Face API - %s", HF_MODEL_ID)
        elif self.use_openai:
            logger.info("LLM: Using OpenAI API")
        else:
            logger.warning("LLM: No API key found. Using rule-based fallback.")

    def _init_offline_translation(self) -> None:
        try:
            import argostranslate.translate as argos_translate

            self.argos_translate = argos_translate
            logger.info("Translation: Argos offline translator available.")
        except Exception:
            self.argos_translate = None
            logger.info("Translation: Argos offline translator not installed.")

    def generate_answer(
        self,
        question: str,
        context: List[Dict],
        history: str = "",
        user_location: str | None = None,
        response_language: str = "English",
    ) -> Tuple[str, List[str], float]:
        """Returns (answer_text, laws_cited, confidence_score)."""
        # Resolve response language into a normalized code and human label
        code, label = self.resolve_language(response_language)
        logger.info("LLM: Requested language code=%s label=%s", code, label)

        if self.use_hf:
            answer, laws, confidence = self._hf_generate(
                question, context, history, user_location, label
            )
        elif self.use_openai:
            answer, laws, confidence = self._openai_generate(
                question, context, history, user_location, label
            )
        else:
            answer, laws, confidence = self._fallback_in_language(question, context, code)

        if code != "en" and not self._has_response_script(answer, code):
            answer = self._translate_if_needed(answer, code)
        return answer, laws, confidence

    def resolve_language(self, response_language: str) -> Tuple[str, str]:
        """Return a tuple (iso_code, human_label) for a frontend language value.

        Accepts either ISO codes (e.g. 'hi') or labels (e.g. 'Hindi').
        Falls back to English when unknown.
        """
        if isinstance(response_language, str) and re.match(
            r"^[a-z]{2,3}(-[A-Z]{2})?$", response_language
        ):
            code = response_language.split("-")[0]
            label = CODE_TO_LABEL.get(code, CODE_TO_LABEL.get("default", "English"))
            return code, label
        # If a label like 'Hindi' was provided, map to code if possible
        code = LANGUAGE_TO_CODE.get(response_language, None)
        if code:
            label = CODE_TO_LABEL.get(code, CODE_TO_LABEL.get("default", "English"))
            return code, label
        # Try reverse lookup (label provided but not in LANGUAGE_TO_CODE)
        lower = (response_language or "").strip().lower()
        for lbl, c in LANGUAGE_TO_CODE.items():
            if lbl.lower() == lower:
                return c, CODE_TO_LABEL.get(c, CODE_TO_LABEL.get("default", "English"))
        return "en", CODE_TO_LABEL.get("default", "English")

    def _hf_generate(self, question, context, history, user_location, response_language):
        context_text = self._format_context(context)
        prompt = self._build_prompt(
            question, context_text, history, user_location, response_language
        )

        try:
            resp = requests.post(
                HF_API_URL,
                headers={"Authorization": f"Bearer {HF_API_TOKEN}"},
                json={
                    "inputs": prompt,
                    "parameters": {
                        "max_new_tokens": 600,
                        "temperature": 0.3,
                        "do_sample": True,
                        "return_full_text": False,
                    },
                },
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()

            if isinstance(data, list) and data:
                answer = data[0].get("generated_text", "").strip()
            elif isinstance(data, dict):
                answer = data.get("generated_text", "").strip()
            else:
                raise ValueError("Unexpected HF response format")

            laws = self._extract_laws(answer)
            confidence = 0.82 if laws else 0.65
        except Exception:
            logger.exception("HF API error")
            return self._fallback_in_language(question, context, response_language)
        else:
            return answer, laws, confidence

    def _openai_generate(self, question, context, history, user_location, response_language):
        try:
            import openai

            openai.api_key = OPENAI_API_KEY
            context_text = self._format_context(context)

            messages = [{"role": "system", "content": SYSTEM_PROMPT}]
            if history:
                for line in history.strip().split("\n"):
                    if line.startswith("User:"):
                        messages.append({"role": "user", "content": line[5:].strip()})
                    elif line.startswith("Assistant:"):
                        messages.append({"role": "assistant", "content": line[10:].strip()})

            user_msg = (
                f"LEGAL CONTEXT:\n{context_text}\n\n"
                f"RESPONSE LANGUAGE: {response_language}\n\n"
                f"QUESTION: {question}"
            )
            if user_location:
                user_msg += f"\n\nUser is in: {user_location}"
            messages.append({"role": "user", "content": user_msg})

            resp = openai.ChatCompletion.create(
                model="gpt-3.5-turbo",
                messages=messages,
                temperature=0.3,
                max_tokens=600,
            )
            answer = resp.choices[0].message.content.strip()
            laws = self._extract_laws(answer)
        except Exception:
            logger.exception("OpenAI API error")
            return self._fallback_in_language(question, context, response_language)
        else:
            return answer, laws, 0.88

    def _fallback_in_language(
        self, question: str, context: List[Dict], response_language: str
    ) -> Tuple[str, List[str], float]:
        answer, laws, confidence = self._fallback_generate(question, context)
        return self._translate_if_needed(answer, response_language), laws, confidence

    def _fallback_generate(
        self, question: str, context: List[Dict], response_language: str = "English"
    ) -> Tuple[str, List[str], float]:
        if not context:
            msg = (
                "I could not find specific information for this legal question. "
                "Please consult a lawyer or call NALSA helpline at 15100 for free legal aid."
            )
            return msg, [], 0.3

        top = context[0]
        text = top.get("text", "")
        source = top.get("source", "")
        acts = top.get("acts", [])

        extra = ""
        if len(context) > 1:
            extra = "\n\nAdditional relevant law: " + context[1].get("text", "")[:300] + "..."

        penalty_notes = self._build_penalty_notes(question, context)
        penalty_block = ""
        if penalty_notes:
            penalty_block = "\n\nPunishment and Fine (indicative):\n- " + "\n- ".join(penalty_notes)

        answer = (
            f"{text}{extra}{penalty_block}\n\nSource: {source}\n\n"
            "Next steps: Contact your nearest Legal Services Authority or call 15100."
        )
        return answer, acts, 0.7

    def _format_context(self, context: List[Dict]) -> str:
        if not context:
            return "No specific legal context found."
        parts = []
        for i, item in enumerate(context, 1):
            parts.append(f"[{i}] {item.get('source', '')}\n{item.get('text', '')}")
        return "\n\n".join(parts)

    def _build_prompt(self, question, context_text, history, user_location, response_language):
        loc_note = f"\nUser location: {user_location}" if user_location else ""
        return f"""<s>[INST] {SYSTEM_PROMPT}

LEGAL CONTEXT:
{context_text}
{loc_note}

RESPONSE LANGUAGE: {response_language}

CONVERSATION HISTORY:
{history}

USER QUESTION: {question} [/INST]"""

    def _extract_laws(self, text: str) -> List[str]:
        patterns = [
            r"(?:Section \d+[A-Z]? of )?(?:the )?[A-Z][A-Za-z\s]+ Act,? \d{4}",
            r"(?:Section \d+[A-Z]? of )?(?:the )?Bharatiya [A-Za-z\s]+,? \d{4}",
            r"Article \d+ of the (?:Indian )?Constitution",
            r"IPC Section \d+",
            r"CrPC Section \d+",
            r"BNS Section \d+[A-Z]?",
            r"BNSS Section \d+[A-Z]?",
            r"BSA Section \d+[A-Z]?",
        ]
        found = set()
        for pattern in patterns:
            for match in re.findall(pattern, text):
                found.add(match.strip())
        return list(found)[:5]

    def _build_penalty_notes(self, question: str, context: List[Dict]) -> List[str]:
        q = question.lower()
        notes: List[str] = []

        for item in context:
            for act in item.get("acts", []):
                for key, lines in PENALTY_GUIDE.items():
                    if key.lower() in act.lower():
                        notes.extend(lines)

        # Keyword-level safety net for common criminal queries.
        if any(k in q for k in ["murder", "homicide"]):
            notes.append(
                "For homicide/murder classification, exact punishment depends on proved ingredients and the specific section applied by court."
            )
        if "theft" in q or "stolen" in q:
            notes.append(
                "For theft, punishment/fine vary based on value, aggravating facts, and the exact section invoked."
            )
        if "fir" in q or "arrest" in q:
            notes.append(
                "FIR/arrest provisions are procedural; final punishment flows from charges proved under substantive law."
            )

        # De-duplicate while preserving order.
        seen = set()
        unique = []
        for n in notes:
            if n in seen:
                continue
            seen.add(n)
            unique.append(n)
        return unique[:5]

    def _translate_if_needed(self, text: str, response_language: str) -> str:
        # response_language may be an ISO code (e.g. 'hi', 'en') sent from frontend
        # or a language label (e.g. 'Hindi', 'English'). Accept both forms.
        lang_code, _ = self.resolve_language(response_language)
        if lang_code == "en":
            return text
        translated = self._translate_text(text, "en", lang_code)
        if self._has_response_script(translated, lang_code):
            return translated
        raise TranslationUnavailableError(
            f"Translation to {CODE_TO_LABEL.get(lang_code, 'the requested language')} failed."
        )

    def translate_text(self, text: str, source_language: str, target_language: str) -> str:
        """Translate a chat question for English-language legal retrieval."""
        source_code = (
            "auto" if source_language == "auto" else self.resolve_language(source_language)[0]
        )
        target_code, _ = self.resolve_language(target_language)
        if source_code == "auto" and target_code == "en" and text.isascii():
            return text
        return self._translate_text(text, source_code, target_code)

    def _translate_text(self, text: str, source_code: str, target_code: str) -> str:
        if source_code == target_code:
            return text
        if source_code != "auto" and TRANSLATION_MODE in {"offline", "hybrid"}:
            translated = self._translate_offline(text, from_code=source_code, to_code=target_code)
            if translated and translated.strip() != text.strip():
                return translated
            if TRANSLATION_MODE == "offline":
                raise TranslationUnavailableError(
                    f"Offline translation is not installed for {source_code} to {target_code}."
                )
        try:
            resp = requests.get(
                "https://translate.googleapis.com/translate_a/single",
                params={
                    "client": "gtx",
                    "sl": source_code,
                    "tl": target_code,
                    "dt": "t",
                    "q": text,
                },
                timeout=12,
            )
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, list) or not data or not isinstance(data[0], list):
                raise ValueError("Unexpected translation response format")
            translated = "".join(part[0] for part in data[0] if part and part[0])
        except (requests.RequestException, ValueError, TypeError, IndexError, KeyError) as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            logger.warning(
                "Fallback translation failed (%s); error=%s status=%s",
                f"{source_code}->{target_code}",
                type(exc).__name__,
                status_code,
            )
            raise TranslationUnavailableError(
                f"Translation from {source_code} to {target_code} is temporarily unavailable."
            ) from exc
        if source_code == "auto" and target_code == "en" and translated.strip() == text.strip():
            return text
        if not translated or translated.strip() == text.strip():
            raise TranslationUnavailableError(
                f"Translation from {source_code} to {target_code} returned no translated text."
            )
        return translated

    @staticmethod
    def _has_response_script(text: str, language_code: str) -> bool:
        ranges = SCRIPT_RANGES.get(language_code, ())
        letters = [character for character in text if character.isalpha()]
        if not letters:
            return True
        matching_letters = sum(
            any(start <= ord(character) <= end for start, end in ranges) for character in letters
        )
        return matching_letters >= max(2, (len(letters) + 9) // 10)

    def _translate_offline(self, text: str, from_code: str, to_code: str) -> str:
        """Translate using local Argos packages. Returns empty string if unavailable."""
        if not self.argos_translate:
            return ""
        try:
            langs = self.argos_translate.get_installed_languages()
            from_lang = next((lang for lang in langs if lang.code == from_code), None)
            to_lang = next((lang for lang in langs if lang.code == to_code), None)
            if not from_lang or not to_lang:
                return ""
            translation = from_lang.get_translation(to_lang)
            return (translation.translate(text) or "").strip()
        except Exception as exc:
            logger.warning("Offline translation failed (%s -> %s): %s", from_code, to_code, exc)
            return ""
