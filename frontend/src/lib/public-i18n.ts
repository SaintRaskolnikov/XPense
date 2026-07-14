import type { TranslationMap } from "@/lib/i18n";

type PublicLanguage = "en" | "pt";

const publicTranslations: Record<PublicLanguage, TranslationMap> = {
  en: {
    already_have_account: "Already have an account?",
    balance: "Balance",
    company: "Company",
    confirm_password: "Confirm Password",
    create_account: "Create Account",
    create_your_account: "Create your account",
    creating_account: "Creating account",
    documents: "Documents",
    email_address: "Email Address",
    finance_workspace: "Finance workspace",
    go_to_dashboard: "Go to dashboard",
    goals: "Goals",
    language: "Language",
    language_english: "English",
    language_french: "French",
    language_german: "German",
    language_portuguese: "Portuguese",
    login_new_here: "New here?",
    login_side_detail: "The new UI is deployed separately and keeps the existing backend as the secure source of truth.",
    login_side_intro: "A faster interface for the finance flows already running in Django.",
    page_could_not_load: "The page could not be loaded.",
    page_not_found: "Page not found",
    password: "Password",
    register_intro: "Start with the new interface, backed by Django.",
    reports: "Reports",
    route_not_available: "This route is not available in the new interface.",
    sign_in: "Sign In",
    signing_in: "Signing in",
    something_went_wrong: "Something went wrong",
    teams: "Teams",
    try_again: "Try again",
    username: "Username",
  },
  pt: {
    already_have_account: "Já tens conta?",
    balance: "Saldo",
    company: "Empresa",
    confirm_password: "Confirmar Palavra-passe",
    create_account: "Criar Conta",
    create_your_account: "Criar a tua conta",
    creating_account: "A criar conta",
    documents: "Documentos",
    email_address: "Endereço de email",
    finance_workspace: "Espaço financeiro",
    go_to_dashboard: "Ir para o painel",
    goals: "Objetivos",
    language: "Idioma",
    language_english: "Inglês",
    language_french: "Francês",
    language_german: "Alemão",
    language_portuguese: "Português",
    login_new_here: "Novo por aqui?",
    login_side_detail: "A nova interface é publicada separadamente e mantém o backend Django como fonte segura da verdade.",
    login_side_intro: "Uma interface mais rápida para os fluxos financeiros que já correm em Django.",
    page_could_not_load: "Não foi possível carregar a página.",
    page_not_found: "Página não encontrada",
    password: "Palavra-passe",
    register_intro: "Começa na nova interface, com o Django por trás.",
    reports: "Relatórios",
    route_not_available: "Esta rota não está disponível na nova interface.",
    sign_in: "Iniciar Sessão",
    signing_in: "A iniciar sessão",
    something_went_wrong: "Algo correu mal",
    teams: "Equipas",
    try_again: "Tentar novamente",
    username: "Nome de utilizador",
  },
};

export function languageFromAcceptLanguage(value?: string | null): PublicLanguage {
  return value?.toLowerCase().startsWith("pt") ? "pt" : "en";
}

export function publicTranslationsForLanguage(language?: string | null) {
  const resolvedLanguage = languageFromAcceptLanguage(language);
  return {
    language: resolvedLanguage,
    translations: publicTranslations[resolvedLanguage],
  };
}
