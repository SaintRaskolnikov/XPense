"use client";

import Link from "next/link";
import { useActionState } from "react";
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
        <label className="space-y-1.5">
          <span className="text-sm font-medium text-slate-700">
            {t("project_budget", "Orçamento")}
          </span>
          <Input
            name="budget"
            type="number"
            min="0"
            step="0.01"
            required
            defaultValue={project?.budget?.replace(/[^d.,-]/g, "") || "0.00"}
          />
          <span className="text-xs text-slate-500">
            {t("project_budget_help", "Valor máximo previsto para o projeto.")}
          </span>
        </label>
        {scope === "company" ? (
          <label className="space-y-1.5">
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
          </label>
        ) : (
          <label className="space-y-1.5">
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
        <div className="grid gap-4 sm:grid-cols-2">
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
  translations,
}: {
  scope: ProjectScope;
  project: Project;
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
                {tax.entity ? ` · ${tax.entity}` : ""} · {tax.statusLabel}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <strong>{money(tax.amount)}</strong>
              {tax.status === "charged" ? (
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
                    />
                  </label>
                  <label className="space-y-1.5 sm:col-span-2">
                    <span className="text-sm font-medium text-slate-700">
                      {t("project_movement_category", "Categoria / finalidade")}
                    </span>
                    <Input name="category" defaultValue="project" />
                  </label>
                  <div className="flex items-center gap-3 sm:col-span-2">
                    <Button disabled={movementPending}>
                      <PlusCircle className="h-4 w-4" />
                      {t("project_add_movement", "Adicionar movimento")}
                    </Button>
                    <Message state={movementState} />
                  </div>
                </form>
                <div className="mt-5 divide-y divide-slate-100 border-t border-slate-100">
                  {(project.transactions || []).map((movement) => (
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
                        {money(movement.amount)}
                      </strong>
                    </Link>
                  ))}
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
                {(project.records || []).map((record) => (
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
                    <strong>{money(record.totalAmount)}</strong>
                  </Link>
                ))}
              </CardContent>
            </Card>
          )}
        </div>
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold text-slate-950">
                {t("project_taxes", "Impostos do projeto")}
              </h2>
              <p className="text-sm text-slate-500">
                {t(
                  "project_taxes_help",
                  "Acompanhe os impostos apurados e pagos. Um pagamento cria o movimento de saída.",
                )}
              </p>
            </CardHeader>
            <CardContent className="space-y-5">
              <TaxForm
                scope={scope}
                project={project}
                translations={translations}
              />
              <div className="border-t border-slate-100 pt-5">
                <TaxList
                  scope={scope}
                  project={project}
                  translations={translations}
                />
              </div>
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
                {(project.documents || []).length ? (
                  project.documents?.map((document) => (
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
              </CardContent>
            </Card>
          ) : null}
        </div>
      </section>
    </div>
  );
}
