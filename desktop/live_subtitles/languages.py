"""Languages the live model writes."""

# Locales the multilingual model transcribes out of the box (model card: "transcription-ready"
# and "broad-coverage" tiers). Keys are what the runtime's prompt dictionary accepts.
LANGUAGES: dict[str, str] = {
    "auto": "Automatic", "en": "English",
    "es-ES": "Spanish (Spain)", "es-US": "Spanish (Latin America)",
    "fr-FR": "French", "fr-CA": "French (Canada)", "de-DE": "German", "it-IT": "Italian",
    "pt-BR": "Portuguese (Brazil)", "pt-PT": "Portuguese (Portugal)", "nl-NL": "Dutch",
    "tr-TR": "Turkish", "ru-RU": "Russian", "uk-UA": "Ukrainian", "ar-AR": "Arabic",
    "hi-IN": "Hindi", "ja-JP": "Japanese", "ko-KR": "Korean", "vi-VN": "Vietnamese",
    "zh-CN": "Mandarin", "pl-PL": "Polish", "sv-SE": "Swedish", "cs-CZ": "Czech",
    "nb-NO": "Norwegian", "da-DK": "Danish", "bg-BG": "Bulgarian", "fi-FI": "Finnish",
    "hr-HR": "Croatian", "sk-SK": "Slovak", "hu-HU": "Hungarian", "ro-RO": "Romanian",
    "et-EE": "Estonian",
}
