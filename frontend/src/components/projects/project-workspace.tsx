"use client";

import Link from "next/link";
import { useActionState, useState } from "react";
import {
  ArrowDownRight,
  ArrowLeft,
  ArrowUpRight,
  Check,
  FileText,
  FolderKanban,
  PlusCircle,
  Save,
  Users,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { ClientPaginationControls } from "@/components/client-pagination-controls";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  initialMutationState,
  type MutationState,
} from "@/lib/django/mutation-state";
import { translate } from "@/lib/i18n";
import { money } from "@/lib/xpense-format";
import type { CompanyBankAccount, Project } from "@/types/xpense";
import {
  createProjectAction,
  createProjectTaxAction,
  createProjectTransactionAction,
  inviteProjectMemberAction,
  payProjectTaxAction,
  updateProjectAction,
  type ProjectScope,
} from "@/app/(app)/tracker/project-actions";

type TranslationMap = Record<string, string>;

function Message({ state }: { state: MutationState }) {
  if (!state.message) {
    return null;
  }
  return (
    <p
      className={
        state.status === "error"
          ? "text-sm text-rose-700"
          : "text-sm text-emerald-700"
      }
    >
      {state.message}
    </p>
  );
}

function FieldError({ state, name }: { state: MutationState; name: string }) {
  const error = state.fieldErrors?.[name]?.[0];
  return error ? <span className="text-xs text-rose-600">{error}</span> : null;
}

const inputClass =
  "h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";
const textareaClass =
  "min-h-24 w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100";

function projectBudgetInputValue(value?: string) {
  const rawValue = String(value || "").trim().replace(/[^\d,.-]/g, "");
  if (!rawValue) {
    return "0.00";
  }
  if (rawValue.includes(",") && rawValue.includes(".")) {
    return rawValue.lastIndexOf(",") > rawValue.lastIndexOf(".")
      ? rawValue.replace(/\./g, "").replace(",", ".")
      : rawValue.replace(/,/g, "");
  }
  return rawValue.replace(",", ".");
}

function ProjectForm({
  scope,
  project,
  availableMembers,
  bankAccounts,
  translations,
}: {
  scope: ProjectScope;
  project?: Project;
  availableMembers?: Project["availableMembers"];
  bankAccounts?: CompanyBankAccount[];
  translations: TranslationMap;
}) {
  const action = project
    ? updateProjectAction.bind(null, scope, project.id)
    : createProjectAction.bind(null, scope);
  const [state, formAction, pending] = useActionState(
    action,
    initialMutationState,
  );
  const [budgetEditable, setBudgetEditable] = useState(!project);
  const t = (key: string, fallback: string) =>
    translate(translations, key, fallback);
  const selectedMembers = new Set(
    (project?.members || []).map((member) => member.id),
  );

  return (
    <form action={formAction} className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <label className="space-y-1.5 md:col-span-2">
          <span className="text-sm font-medium text-slate-700">
            {t("project_name", "Nome do projeto")}
          </span>
          <Input
            name="name"
            required
            defaultValue={project?.name || ""}
            placeholder={t(
              "project_name_placeholder",
              "Ex.: Remodelação da cozinha",
            )}
          />
          <FieldError state={state} name="name" />
        </label>
        <label className="space-y-1.5 md:col-span-2">
          <span className="text-sm font-medium text-slate-700">
            {t("project_description", "Descrição")}
          </span>
          <textarea
            name="description"
            defaultValue={project?.description || ""}
            className={textareaClass}
            placeholder={t(
              "project_description_placeholder",
              "Objetivo, notas e âmbito do projeto",
            )}
          />
        </label>
        <label className="min-w-0 space-y-1.5">
          <span className="flex min-h-[1.25rem] items-center justify-between gap-2 text-sm font-medium text-slate-700">
            <span>{t("project_budget", "Orçamento")}</span>
            {project ? (
              <span className="flex shrink-0 items-center gap-1.5 text-xs font-normal text-slate-500">
                <input
                  type="checkbox"
                  checked={budgetEditable}
                  onChange={(event) => setBudgetEditable(event.target.checked)}
                  className="h-4 w-4 accent-emerald-600"
                />
                {t("project_edit_budget", "Alterar")}
              </span>
            ) : null}
          </span>
          <Input
            name="budget"
            type="number"
            min="0"
            step="0.01"
            required
            defaultValue={projectBudgetInputValue(project?.budget)}
            disabled={Boolean(project && !budgetEditable)}
          />
          <span className="block min-h-[2rem] text-xs leading-snug text-slate-500">
            {t("project_budget_help", "Valor máximo previsto para o projeto.")}
          </span>
        </label>
        {scope === "company" ? (
          <label className="min-w-0 space-y-1.5">
            <span className="text-sm font-medium text-slate-700">
              {t("project_company_account", "Conta bancária do projeto")}
            </span>
            <select
              name="company_bank_account"
              defaultValue={String(project?.sourceAccountId || "")}
              className={inputClass}
            >
              <option value="">
                {t("project_no_account", "Selecionar depois")}
              </option>
              {(bankAccounts || []).map((account) => (
                <option key={account.id} value={account.id}>
                  {account.label}
                  {account.bankName ? ` · ${account.bankName}` : ""}
                </option>
              ))}
            </select>
            <span className="block min-h-[2rem] text-xs leading-snug text-slate-500">
              {t(
                "project_company_account_help",
                "Conta usada por defeito nos movimentos deste projeto.",
              )}
            </span>
          </label>
        ) : (
          <label className="min-w-0 space-y-1.5">
            <span className="text-sm font-medium text-slate-700">
              {t("project_source_account", "Conta de origem")}
            </span>
            <Input
              name="source_account"
              defaultValue={project?.sourceAccount || ""}
              placeholder={t(
                "project_source_account_placeholder",
                "Ex.: Conta poupança obras",
              )}
            />
            <span className="block min-h-[2rem] text-xs leading-snug text-slate-500">
              {t(
                "project_source_account_help",
                "Conta ou origem financeira usada por defeito no projeto.",
              )}
            </span>
          </label>
        )}
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">
            {t("project_status", "Estado")}
          </span>
          <select
            name="status"
            defaultValue={project?.status || "active"}
            className={inputClass}
          >
            <option value="active">
              {t("project_status_active", "Ativo")}
            </option>
            <option value="paused">
              {t("project_status_paused", "Em pausa")}
            </option>
            <option value="completed">
              {t("project_status_completed", "Concluído")}
            </option>
            <option value="archived">
              {t("project_status_archived", "Arquivado")}
            </option>
          </select>
        </label>
        <div className="grid min-w-0 gap-4 md:col-span-2 md:grid-cols-2">
          <label className="space-y-1.5">
            <span className="text-sm font-medium text-slate-700">
              {t("project_start", "Data inicial")}
            </span>
            <Input
              name="start_date"
              type="date"
              defaultValue={project?.startDate || ""}
            />
          </label>
          <label className="space-y-1.5">
            <span className="text-sm font-medium text-slate-700">
              {t("project_end", "Data final")}
            </span>
            <Input
              name="end_date"
              type="date"
              defaultValue={project?.endDate || ""}
            />
          </label>
        </div>
      </div>
      <label className="flex items-start gap-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-3 text-sm text-slate-700">
        <input
          type="checkbox"
          name="show_in_main_movements"
          defaultChecked={project?.showInMainMovements ?? true}
          className="mt-0.5 h-4 w-4 accent-emerald-600"
        />
        <span>
          <strong className="block">
            {t("project_show_main", "Mostrar movimentos na lista principal")}
          </strong>
          <span className="text-xs text-slate-500">
            {t(
              "project_show_main_help",
              "Desative para manter os movimentos visíveis apenas dentro deste projeto.",
            )}
          </span>
        </span>
      </label>
      {scope === "company" && project?.canManageMembers ? (
        <div className="rounded-md border border-slate-200 p-4">
          <input type="hidden" name="members_manage" value="1" />
          <div className="mb-3 flex items-center gap-2">
            <Users className="h-4 w-4 text-emerald-700" />
            <strong>{t("project_members", "Utilizadores incluídos")}</strong>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {(availableMembers || []).map((member) => (
              <label
                key={member.id}
                className="flex min-w-0 items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-sm"
              >
                <input
                  type="checkbox"
                  name="members"
                  value={member.id}
                  defaultChecked={selectedMembers.has(member.id)}
                  className="h-4 w-4 accent-emerald-600"
                />
                <span className="min-w-0 truncate">
                  {member.username}
                  <span className="block truncate text-xs text-slate-500">
                    {member.email}
                  </span>
                </span>
              </label>
            ))}
          </div>
          <label className="mt-3 block max-w-xs space-y-1.5">
            <span className="text-xs font-medium text-slate-600">
              {t("project_member_role", "Permissão no projeto")}
            </span>
            <select
              name="member_role"
              defaultValue="editor"
              className={inputClass}
            >
              <option value="editor">
                {t("project_member_editor", "Pode editar")}
              </option>
              <option value="viewer">
                {t("project_member_viewer", "Só consultar")}
              </option>
            </select>
          </label>
        </div>
      ) : scope === "company" && !project ? (
        <input type="hidden" name="members_manage" value="1" />
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={pending}>
          <Save className="h-4 w-4" />
          {pending
            ? t("saving", "A guardar")
            : project
              ? t("project_save", "Guardar projeto")
              : t("project_create", "Criar projeto")}
        </Button>
        <Message state={state} />
      </div>
    </form>
  );
}

function ProjectInviteForm({
  project,
  translations,
}: {
  project: Project;
  translations: TranslationMap;
}) {
  const [state, formAction, pending] = useActionState(
    inviteProjectMemberAction.bind(null, project.id),
    initialMutationState,
  );
  const t = (key: string, fallback: string) =>
    translate(translations, key, fallback);
  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <Users className="h-5 w-5 text-emerald-700" />
          <h2 className="text-lg font-semibold text-slate-950">
            {t("project_members", "Utilizadores do projeto")}
          </h2>
        </div>
        <p className="text-sm text-slate-500">
          {t(
            "project_invite_help",
            "Convide uma pessoa pelo email ou nome de utilizador. O convite aparece no perfil dessa pessoa e só dá acesso depois de ser aceite.",
          )}
        </p>
      </CardHeader>
      <CardContent className="space-y-4">
        {project.members?.length ? (
          <div className="grid gap-2 sm:grid-cols-2">
            {project.members.map((member) => (
              <div key={member.id} className="rounded-md border border-slate-200 px-3 py-2 text-sm">
                <strong className="block text-slate-950">{member.username}</strong>
                <span className="block text-xs text-slate-500">
                  {member.email} · {member.role === "editor"
                    ? t("project_member_editor", "Pode editar")
                    : t("project_member_viewer", "Só consultar")}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm text-slate-500">
            {t("project_members_empty", "Ainda não existem outros utilizadores neste projeto.")}
          </p>
        )}
        {project.pendingInvitations?.length ? (
          <div className="space-y-2">
            <h3 className="text-sm font-medium text-slate-700">
              {t("project_pending_invites", "Convites pendentes")}
            </h3>
            {project.pendingInvitations.map((invitation) => (
              <div key={invitation.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm">
                <span className="min-w-0 truncate text-amber-900">
                  {invitation.invitedIdentifier} · {invitation.roleLabel}
                </span>
                <span className="shrink-0 text-xs font-medium text-amber-800">
                  {t("pending", "Pendente")}
                </span>
              </div>
            ))}
          </div>
        ) : null}
        <form action={formAction} className="grid gap-3 border-t border-slate-100 pt-4 sm:grid-cols-[minmax(0,1fr)_170px_auto] sm:items-end">
          <label className="min-w-0 space-y-1.5">
            <span className="text-sm font-medium text-slate-700">
              {t("project_invite_user", "Email ou nome de utilizador")}
            </span>
            <Input
              name="user_identifier"
              required
              autoComplete="off"
              placeholder={t("project_invite_user_placeholder", "nome ou email@exemplo.pt")}
            />
          </label>
          <label className="space-y-1.5">
            <span className="text-sm font-medium text-slate-700">
              {t("project_member_role", "Permissão no projeto")}
            </span>
            <select name="role" className={inputClass} defaultValue="viewer">
              <option value="viewer">{t("project_member_viewer", "Só consultar")}</option>
              <option value="editor">{t("project_member_editor", "Pode editar")}</option>
            </select>
          </label>
          <Button disabled={pending}>
            <Users className="h-4 w-4" />
            {pending ? t("sending", "A enviar") : t("project_invite", "Convidar")}
          </Button>
        </form>
        <Message state={state} />
      </CardContent>
    </Card>
  );
}

function ProjectCard({
  project,
  scope,
  translations,
}: {
  project: Project;
  scope: ProjectScope;
  translations: TranslationMap;
}) {
  const href =
    scope === "company"
      ? `/tracker/company/projects/${project.id}/`
      : `/tracker/projects/${project.id}/`;
  const t = (key: string, fallback: string) =>
    translate(translations, key, fallback);
  return (
    <Link
      href={href}
      className="block rounded-md border border-slate-200 bg-white p-4 transition hover:border-emerald-300 hover:shadow-sm"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <strong className="block truncate text-base text-slate-950">
            {project.name}
          </strong>
          <span className="mt-1 block text-sm text-slate-500">
            {project.statusLabel} ·{" "}
            {project.sourceAccount ||
              t("project_no_account", "Sem conta definida")}
          </span>
        </div>
        <FolderKanban className="h-5 w-5 shrink-0 text-emerald-600" />
      </div>
      <div className="mt-4 grid grid-cols-3 gap-2 text-sm">
        <div>
          <span className="block text-xs text-slate-500">
            {t("project_budget", "Orçamento")}
          </span>
          <strong>{money(project.summary.budget)}</strong>
        </div>
        <div>
          <span className="block text-xs text-slate-500">
            {t("project_spent", "Gasto")}
          </span>
          <strong>{money(project.summary.spent)}</strong>
        </div>
        <div>
          <span className="block text-xs text-slate-500">
            {t("project_remaining", "Restante")}
          </span>
          <strong
            className={
              Number(project.summary.remaining) < 0
                ? "text-rose-700"
                : "text-emerald-700"
            }
          >
            {money(project.summary.remaining)}
          </strong>
        </div>
      </div>
    </Link>
  );
}

export function ProjectListClient({
  scope,
  projects,
  translations,
}: {
  scope: ProjectScope;
  projects: Project[];
  translations: TranslationMap;
}) {
  const t = (key: string, fallback: string) =>
    translate(translations, key, fallback);
  return (
    <div className="space-y-6">
      <section>
        <p className="text-sm font-medium text-emerald-700">
          {scope === "company"
            ? t("company_workspace", "Área da empresa")
            : t("personal_finances", "Finanças pessoais")}
        </p>
        <h1 className="mt-1 flex items-center gap-2 text-3xl font-semibold text-slate-950">
          <FolderKanban className="h-7 w-7 text-emerald-600" />
          {t(scope === "company" ? "company_projects" : "projects", "Projetos")}
        </h1>
        <p className="mt-2 max-w-2xl text-sm text-slate-600">
          {t(
            "projects_intro",
            "Organize despesas, orçamento, impostos e documentos por projeto, mantendo cada contexto separado.",
          )}
        </p>
      </section>
      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_390px]">
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {t("project_list", "Os meus projetos")}
            </h2>
          </CardHeader>
          <CardContent className="space-y-3">
            {projects.length ? (
              projects.map((project) => (
                <ProjectCard
                  key={project.id}
                  project={project}
                  scope={scope}
                  translations={translations}
                />
              ))
            ) : (
              <p className="py-8 text-center text-sm text-slate-500">
                {t(
                  "project_empty",
                  "Ainda não existem projetos neste contexto.",
                )}
              </p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold text-slate-950">
              {t("project_new", "Novo projeto")}
            </h2>
            <p className="text-sm text-slate-500">
              {t(
                "project_new_help",
                "Defina o orçamento e a conta de origem desde o início.",
              )}
            </p>
          </CardHeader>
          <CardContent>
            <ProjectForm scope={scope} translations={translations} />
          </CardContent>
        </Card>
      </section>
    </div>
  );
}

function TaxForm({
  scope,
  project,
  translations,
}: {
  scope: ProjectScope;
  project: Project;
  translations: TranslationMap;
}) {
  const [state, formAction, pending] = useActionState(
    createProjectTaxAction.bind(null, scope, project.id),
    initialMutationState,
  );
  const t = (key: string, fallback: string) =>
    translate(translations, key, fallback);
  return (
    <form action={formAction} className="grid gap-3 sm:grid-cols-2">
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">
          {t("project_tax_type", "Tipo de imposto")}
        </span>
        <select name="tax_type" className={inputClass}>
          <option value="vat">IVA</option>
          <option value="withholding">
            {t("project_tax_withholding", "Retenção na fonte")}
          </option>
          <option value="social_security">
            {t("project_tax_ss", "Segurança Social")}
          </option>
          <option value="other">{t("project_tax_other", "Outro")}</option>
        </select>
      </label>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">
          {t("project_tax_amount", "Valor")}
        </span>
        <Input name="amount" type="number" min="0" step="0.01" required />
      </label>
      <label className="space-y-1.5 sm:col-span-2">
        <span className="text-sm font-medium text-slate-700">
          {t("project_tax_description", "Descrição")}
        </span>
        <Input
          name="description"
          required
          placeholder={t(
            "project_tax_description_placeholder",
            "Ex.: IVA da fatura do fornecedor",
          )}
        />
      </label>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">
          {t("project_tax_entity", "Entidade")}
        </span>
        <Input
          name="entity"
          placeholder={t(
            "project_tax_entity_placeholder",
            "Finanças, Segurança Social...",
          )}
        />
      </label>
      <label className="space-y-1.5">
        <span className="text-sm font-medium text-slate-700">
          {t("project_tax_due", "Vencimento")}
        </span>
        <Input name="due_date" type="date" />
      </label>
      <label className="flex items-center gap-2 text-sm text-slate-700 sm:col-span-2">
        <input
          name="status"
          value="paid"
          type="checkbox"
          className="h-4 w-4 accent-emerald-600"
        />
        {t(
          "project_tax_paid_now",
          "Já foi pago e deve criar o movimento de saída",
        )}
      </label>
      <div className="flex items-center gap-3 sm:col-span-2">
        <Button disabled={pending}>
          <PlusCircle className="h-4 w-4" />
          {pending
            ? t("saving", "A guardar")
            : t("project_tax_add", "Registar imposto")}
        </Button>
        <Message state={state} />
      </div>
    </form>
  );
}

function TaxList({
  scope,
  project,
  canEdit,
  translations,
}: {
  scope: ProjectScope;
  project: Project;
  canEdit: boolean;
  translations: TranslationMap;
}) {
  const t = (key: string, fallback: string) =>
    translate(translations, key, fallback);
  const taxes = project.taxes || [];
  return (
    <div className="space-y-3">
      {taxes.length ? (
        taxes.map((tax) => (
          <div
            key={tax.id}
            className="flex flex-col gap-3 rounded-md border border-slate-200 p-3 sm:flex-row sm:items-center sm:justify-between"
          >
            <div className="min-w-0">
              <strong className="block truncate text-sm text-slate-950">
                {tax.description}
              </strong>
              <span className="block text-xs text-slate-500">
                {tax.taxTypeLabel}
                {tax.rate !== "0.0000" ? ` · ${tax.rate}% de ${money(tax.baseAmount)}` : ""}
                {tax.entity ? ` · ${tax.entity}` : ""} · {tax.statusLabel}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <strong>{money(tax.amount)}</strong>
              {tax.status === "charged" && canEdit ? (
                <form
                  action={payProjectTaxAction.bind(
                    null,
                    scope,
                    project.id,
                    tax.id,
                  )}
                >
                  <Button size="sm" variant="secondary">
                    <Check className="h-4 w-4" />
                    {t("project_tax_pay", "Marcar pago")}
                  </Button>
                </form>
              ) : tax.status === "charged" ? (
                <span className="text-sm font-medium text-slate-500">
                  {t("project_tax_pending", "Por pagar")}
                </span>
              ) : (
                <span className="text-sm font-medium text-emerald-700">
                  {t("project_tax_paid", "Pago")}
                </span>
              )}
            </div>
          </div>
        ))
      ) : (
        <p className="text-sm text-slate-500">
          {t("project_tax_empty", "Ainda não existem impostos registados.")}
        </p>
      )}
    </div>
  );
}

export function ProjectDetailClient({
  scope,
  project,
  translations,
}: {
  scope: ProjectScope;
  project: Project;
  translations: TranslationMap;
}) {
  const t = (key: string, fallback: string) =>
    translate(translations, key, fallback);
  const [movementState, movementAction, movementPending] = useActionState(
    createProjectTransactionAction.bind(null, project.id),
    initialMutationState,
  );
  const [movementAmount, setMovementAmount] = useState("");
  const [movementTaxType, setMovementTaxType] = useState("none");
  const [movementTaxRate, setMovementTaxRate] = useState("0");
  const [listPageSize, setListPageSize] = useState(5);
  const [transactionPage, setTransactionPage] = useState(1);
  const [recordPage, setRecordPage] = useState(1);
  const [documentPage, setDocumentPage] = useState(1);
  const transactions = project.transactions || [];
  const records = project.records || [];
  const documents = project.documents || [];
  const pageItems = <T,>(items: T[], page: number) => items.slice((page - 1) * listPageSize, page * listPageSize);
  const baseAmount = Number.parseFloat(movementAmount.replace(",", ".")) || 0;
  const taxRate = Number.parseFloat(movementTaxRate.replace(",", ".")) || 0;
  const calculatedTax = Math.round((baseAmount * taxRate) / 100 * 100) / 100;
  const calculatedTotal = movementTaxType === "withholding"
    ? baseAmount - calculatedTax
    : baseAmount + calculatedTax;
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <Link
            href={
              scope === "company"
                ? "/tracker/company/projects/"
                : "/tracker/projects/"
            }
            className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-950"
          >
            <ArrowLeft className="h-4 w-4" />
            {t("project_back", "Voltar aos projetos")}
          </Link>
          <p className="mt-4 text-sm font-medium text-emerald-700">
            {scope === "company"
              ? t("company_workspace", "Área da empresa")
              : t("personal_finances", "Finanças pessoais")}
          </p>
          <h1 className="mt-1 text-3xl font-semibold text-slate-950">
            {project.name}
          </h1>
          <p className="mt-2 max-w-3xl text-sm text-slate-600">
            {project.description ||
              t("project_no_description", "Sem descrição.")}
          </p>
        </div>
        <span className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm font-medium text-emerald-800">
          {project.statusLabel}
        </span>
      </div>
      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        {[
          ["project_budget", project.summary.budget],
          ["project_income", project.summary.income],
          ["project_spent", project.summary.spent],
          ["project_remaining", project.summary.remaining],
          ["project_taxes_charged", project.summary.taxesCharged],
          ["project_taxes_paid", project.summary.taxesPaid],
        ].map(([key, value]) => (
          <Card key={key}>
            <CardContent className="p-4">
              <span className="block text-xs font-medium text-slate-500">
                {t(
                  key,
                  key === "project_budget"
                    ? "Orçamento"
                    : key === "project_spent"
                      ? "Gasto"
                      : key === "project_remaining"
                        ? "Restante"
                        : key === "project_income"
                          ? "Entradas"
                          : key === "project_taxes_charged"
                            ? "Impostos apurados"
                            : "Impostos pagos",
                )}
              </span>
              <strong className="mt-1 block text-xl text-slate-950">
                {money(value)}
              </strong>
            </CardContent>
          </Card>
        ))}
      </section>
      <section className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_390px]">
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">
                {t("project_definition", "Definição do projeto")}
              </h2>
            </CardHeader>
            <CardContent>
              {project.canEdit ? (
                <ProjectForm
                  scope={scope}
                  project={project}
                  availableMembers={project.availableMembers}
                  bankAccounts={project.bankAccounts}
                  translations={translations}
                />
              ) : (
                <dl className="grid gap-4 text-sm sm:grid-cols-2">
                  <div>
                    <dt className="text-slate-500">
                      {t("project_budget", "Orçamento")}
                    </dt>
                    <dd className="font-semibold text-slate-950">
                      {money(project.budget)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">
                      {t("project_source_account", "Conta de origem")}
                    </dt>
                    <dd className="font-semibold text-slate-950">
                      {project.sourceAccount ||
                        t("project_no_account", "Sem conta definida")}
                    </dd>
                  </div>
                  <div className="sm:col-span-2">
                    <dt className="text-slate-500">
                      {t(
                        "project_show_main",
                        "Mostrar movimentos na lista principal",
                      )}
                    </dt>
                    <dd className="font-semibold text-slate-950">
                      {project.showInMainMovements
                        ? t("yes", "Sim")
                        : t("no", "Não")}
                    </dd>
                  </div>
                </dl>
              )}
            </CardContent>
          </Card>
          {scope === "personal" && project.canManageMembers ? (
            <ProjectInviteForm project={project} translations={translations} />
          ) : null}
          {scope === "personal" ? (
            <Card>
              <CardHeader>
                <h2 className="text-lg font-semibold text-slate-950">
                  {t("project_movements", "Movimentos do projeto")}
                </h2>
                <p className="text-sm text-slate-500">
                  {t(
                    "project_movements_help",
                    "Registe entradas e despesas sem as misturar com outros projetos.",
                  )}
                </p>
              </CardHeader>
              <CardContent>
                {project.canEdit ? (
                <form
                  action={movementAction}
                  className="grid gap-3 sm:grid-cols-2"
                >
                  <label className="space-y-1.5 sm:col-span-2">
                    <span className="text-sm font-medium text-slate-700">
                      {t("project_movement_description", "Descrição")}
                    </span>
                    <Input name="description" required />
                  </label>
                  <label className="space-y-1.5">
                    <span className="text-sm font-medium text-slate-700">
                      {t("project_movement_type", "Tipo")}
                    </span>
                    <select name="transaction_type" className={inputClass}>
                      <option value="expense">
                        {t("project_expense", "Despesa")}
                      </option>
                      <option value="add">
                        {t("project_income", "Entrada")}
                      </option>
                    </select>
                  </label>
                  <label className="space-y-1.5">
                    <span className="text-sm font-medium text-slate-700">
                      {t("project_movement_amount", "Valor")}
                    </span>
                    <Input
                      name="amount"
                      type="number"
                      min="0"
                      step="0.01"
                      required
                      onChange={(event) => setMovementAmount(event.target.value)}
                    />
                  </label>
                  <label className="space-y-1.5 sm:col-span-2">
                    <span className="text-sm font-medium text-slate-700">
                      {t("project_movement_category", "Categoria / finalidade")}
                    </span>
                    <Input name="category" defaultValue="project" />
                  </label>
                  <fieldset className="space-y-3 rounded-md border border-emerald-100 bg-emerald-50/50 p-4 sm:col-span-2">
                    <legend className="px-1 text-sm font-semibold text-slate-950">
                      {t("project_movement_taxes", "Impostos deste movimento")}
                    </legend>
                    <p className="text-xs text-slate-600">
                      {t(
                        "project_movement_taxes_help",
                        "Opcional. Escolha um imposto e a taxa; o valor total é calculado automaticamente.",
                      )}
                    </p>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <label className="space-y-1.5">
                        <span className="text-sm font-medium text-slate-700">
                          {t("project_tax_type", "Tipo de imposto")}
                        </span>
                        <select
                          name="tax_type"
                          className={inputClass}
                          value={movementTaxType}
                          onChange={(event) => setMovementTaxType(event.target.value)}
                        >
                          <option value="none">
                            {t("project_tax_none", "Sem imposto")}
                          </option>
                          <option value="vat">IVA</option>
                          <option value="withholding">
                            {t("project_tax_withholding", "Retenção na fonte")}
                          </option>
                          <option value="social_security">
                            {t("project_tax_ss", "Segurança Social")}
                          </option>
                          <option value="other">
                            {t("project_tax_other", "Outro imposto")}
                          </option>
                        </select>
                      </label>
                      <label className="space-y-1.5">
                        <span className="text-sm font-medium text-slate-700">
                          {t("project_tax_rate", "Taxa (%)")}
                        </span>
                        <Input
                          name="tax_rate"
                          type="number"
                          min="0"
                          max="100"
                          step="0.01"
                          list="project-tax-rates"
                          value={movementTaxRate}
                          onChange={(event) => setMovementTaxRate(event.target.value)}
                          disabled={movementTaxType === "none"}
                        />
                        <datalist id="project-tax-rates">
                          <option value="0" />
                          <option value="6" />
                          <option value="13" />
                          <option value="23" />
                        </datalist>
                      </label>
                      {movementTaxType !== "none" ? (
                        <>
                          <label className="space-y-1.5">
                            <span className="text-sm font-medium text-slate-700">
                              {t("project_tax_description", "Descrição do imposto")}
                            </span>
                            <Input
                              name="tax_description"
                              placeholder={t(
                                "project_tax_description_placeholder",
                                "Ex.: IVA da fatura",
                              )}
                            />
                          </label>
                          <label className="space-y-1.5">
                            <span className="text-sm font-medium text-slate-700">
                              {t("project_tax_entity", "Entidade")}
                            </span>
                            <Input
                              name="tax_entity"
                              placeholder={t(
                                "project_tax_entity_placeholder",
                                "Finanças, Segurança Social...",
                              )}
                            />
                          </label>
                          <label className="space-y-1.5">
                            <span className="text-sm font-medium text-slate-700">
                              {t("project_tax_due", "Data de vencimento")}
                            </span>
                            <Input name="tax_due_date" type="date" />
                          </label>
                        </>
                      ) : null}
                    </div>
                    <div className="grid gap-2 border-t border-emerald-100 pt-3 text-sm sm:grid-cols-3">
                      <span>
                        <span className="block text-xs text-slate-500">
                          {t("project_tax_base", "Base")}
                        </span>
                        <strong>{money(baseAmount)}</strong>
                      </span>
                      <span>
                        <span className="block text-xs text-slate-500">
                          {t("project_tax_calculated", "Imposto calculado")}
                        </span>
                        <strong>{money(calculatedTax)}</strong>
                      </span>
                      <span>
                        <span className="block text-xs text-slate-500">
                          {t("project_movement_total", "Total do movimento")}
                        </span>
                        <strong>{money(calculatedTotal)}</strong>
                      </span>
                    </div>
                  </fieldset>
                  <div className="flex items-center gap-3 sm:col-span-2">
                    <Button disabled={movementPending}>
                      <PlusCircle className="h-4 w-4" />
                      {t("project_add_movement", "Adicionar movimento")}
                    </Button>
                    <Message state={movementState} />
                  </div>
                </form>
                ) : (
                  <p className="rounded-md border border-slate-200 bg-slate-50 px-3 py-3 text-sm text-slate-600">
                    {t("project_view_only_help", "Tem acesso de consulta a este projeto. Apenas proprietários e editores podem registar movimentos.")}
                  </p>
                )}
                <div className="mt-5 divide-y divide-slate-100 border-t border-slate-100">
                  {pageItems(transactions, transactionPage).map((movement) => (
                    <Link
                      key={movement.id}
                      href={movement.url}
                      className="flex items-center justify-between gap-3 py-3 hover:bg-slate-50"
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <span
                          className={
                            movement.transactionType === "add"
                              ? "text-emerald-700"
                              : "text-rose-700"
                          }
                        >
                          {movement.transactionType === "add" ? (
                            <ArrowUpRight className="h-4 w-4" />
                          ) : (
                            <ArrowDownRight className="h-4 w-4" />
                          )}
                        </span>
                        <span className="min-w-0">
                          <strong className="block truncate text-sm">
                            {movement.description}
                          </strong>
                          <span className="block text-xs text-slate-500">
                            {movement.category} · {movement.date.slice(0, 10)}
                            {movement.taxType !== "none" && movement.taxTypeLabel
                              ? ` · ${movement.taxTypeLabel} ${Number(movement.taxRate)}% · ${t("project_tax_calculated", "imposto")} ${money(movement.taxAmount)}`
                              : ""}
                          </span>
                        </span>
                      </span>
                      <strong
                        className={
                          movement.transactionType === "add"
                            ? "text-emerald-700"
                            : "text-slate-950"
                        }
                      >
                        {money(movement.totalAmount || movement.amount)}
                      </strong>
                    </Link>
                  ))}
                  <ClientPaginationControls page={transactionPage} pageSize={listPageSize} total={transactions.length} onPageChange={setTransactionPage} onPageSizeChange={(size) => { setListPageSize(size); setTransactionPage(1); setRecordPage(1); setDocumentPage(1); }} translations={translations} />
                </div>
              </CardContent>
            </Card>
          ) : (
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-semibold text-slate-950">
                      {t("project_company_records", "Movimentos da empresa")}
                    </h2>
                    <p className="text-sm text-slate-500">
                      {t(
                        "project_company_records_help",
                        "Use o formulário fiscal completo para manter IVA, retenções, pagamento e documentos.",
                      )}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button asChild size="sm">
                      <Link
                        href={`/tracker/company/records/add/?project=${project.id}`}
                      >
                        <PlusCircle className="h-4 w-4" />
                        {t("project_new_record", "Novo movimento")}
                      </Link>
                    </Button>
                    <Button asChild size="sm" variant="secondary">
                      <Link href={`/tracker/company/records/scan/?project=${project.id}`}>
                        <FolderKanban className="h-4 w-4" />
                        {t("project_scan_invoice", "Ler fatura QR")}
                      </Link>
                    </Button>
                    <Button asChild size="sm" variant="secondary">
                      <Link
                        href={`/tracker/company/documents/add/?project=${project.id}`}
                      >
                        <FileText className="h-4 w-4" />
                        {t("project_new_document", "Novo documento")}
                      </Link>
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="divide-y divide-slate-100 p-0">
                {pageItems(records, recordPage).map((record) => (
                  <Link
                    key={record.id}
                    href={record.url}
                    className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50"
                  >
                    <span className="min-w-0">
                      <strong className="block truncate text-sm">
                        {record.description}
                      </strong>
                      <span className="block text-xs text-slate-500">
                        {record.recordTypeLabel} · {record.category} ·{" "}
                        {record.issueDate}
                      </span>
                    </span>
                    <strong>{record.displayAmount === null ? translate(translations, "company_debt_amount_unknown", "Outstanding amount unknown") : money(record.displayAmount)}</strong>
                  </Link>
                ))}
                <ClientPaginationControls page={recordPage} pageSize={listPageSize} total={records.length} onPageChange={setRecordPage} onPageSizeChange={(size) => { setListPageSize(size); setTransactionPage(1); setRecordPage(1); setDocumentPage(1); }} translations={translations} />
              </CardContent>
            </Card>
          )}
        </div>
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">
                {t("project_taxes", "Impostos dos movimentos")}
              </h2>
              <p className="text-sm text-slate-500">
                {t(
                  "project_taxes_help",
                  "Os impostos são calculados no movimento. Acompanhe aqui os valores apurados e pague-os quando aplicável.",
                )}
              </p>
            </CardHeader>
            <CardContent className="space-y-5">
              <TaxList scope={scope} project={project} canEdit={project.canEdit} translations={translations} />
              {project.canEdit ? <details className="rounded-md border border-slate-200 bg-slate-50 p-4">
                <summary className="cursor-pointer text-sm font-semibold text-slate-800">
                  {t(
                    "project_tax_standalone_toggle",
                    "Registar uma obrigação sem movimento",
                  )}
                </summary>
                <p className="mt-3 text-sm text-slate-600">
                  {t(
                    "project_tax_standalone_help",
                    "Use esta opção apenas para uma obrigação que não nasceu de um movimento do projeto.",
                  )}
                </p>
                <div className="mt-4 border-t border-slate-200 pt-4">
                  <TaxForm scope={scope} project={project} translations={translations} />
                </div>
              </details> : null}
            </CardContent>
          </Card>
          {scope === "company" ? (
            <Card>
              <CardHeader>
                <h2 className="text-lg font-semibold text-slate-950">
                  {t("project_documents", "Documentos agregados")}
                </h2>
              </CardHeader>
              <CardContent className="space-y-3">
                {documents.length ? (
                  pageItems(documents, documentPage).map((document) => (
                    <Link
                      key={document.id}
                      href={document.url}
                      className="block rounded-md border border-slate-200 p-3 hover:border-emerald-300"
                    >
                      <strong className="block truncate text-sm">
                        {document.title}
                      </strong>
                      <span className="text-xs text-slate-500">
                        {document.documentTypeLabel} ·{" "}
                        {document.issueDate || ""}
                      </span>
                    </Link>
                  ))
                ) : (
                  <p className="text-sm text-slate-500">
                    {t(
                      "project_documents_empty",
                      "Ainda não existem documentos agregados.",
                    )}
                  </p>
                )}
                {documents.length ? <ClientPaginationControls page={documentPage} pageSize={listPageSize} total={documents.length} onPageChange={setDocumentPage} onPageSizeChange={(size) => { setListPageSize(size); setTransactionPage(1); setRecordPage(1); setDocumentPage(1); }} translations={translations} /> : null}
              </CardContent>
            </Card>
          ) : null}
        </div>
      </section>
    </div>
  );
}
