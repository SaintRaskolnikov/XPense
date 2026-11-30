"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Input } from "@/components/ui/input";
import { translate, type TranslationMap } from "@/lib/i18n";
import { matchingProcedures, surgicalProcedures } from "./procedure-catalog";

export function ProcedureInput({ initial, additionalOptions, translations }: {
  initial: string;
  additionalOptions: readonly string[];
  translations: TranslationMap;
}) {
  const [value, setValue] = useState(initial);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const inputRef = useRef<HTMLInputElement>(null);
  const listId = useId();
  const t = (key: string, fallback: string) => translate(translations, key, fallback);
  const options = useMemo(() => additionalOptions.length ? [...surgicalProcedures, ...additionalOptions] : surgicalProcedures, [additionalOptions]);
  const matches = useMemo(() => matchingProcedures(options, value), [options, value]);
  useEffect(() => {
    if (open && active >= 0) document.getElementById(`${listId}-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [active, listId, open]);

  function choose(option: string) {
    if (inputRef.current) inputRef.current.value = option;
    setValue(option);
    setOpen(false);
    setActive(-1);
  }

  return (
    <div className="relative min-w-0">
      <Input
        name="description"
        ref={inputRef}
        role="combobox"
        aria-label={t("company_service_description", "Procedure description")}
        aria-autocomplete="list"
        aria-expanded={open && matches.length > 0}
        aria-controls={open && matches.length ? listId : undefined}
        aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined}
        defaultValue={initial}
        onChange={(event) => { setValue(event.target.value); setOpen(true); setActive(-1); }}
        onFocus={(event) => { setValue(event.target.value); setOpen(true); }}
        onBlur={() => { setOpen(false); setActive(-1); }}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" && matches.length) {
            event.preventDefault();
            setOpen(true);
            setActive((current) => Math.min(current + 1, matches.length - 1));
          } else if (event.key === "ArrowUp" && matches.length) {
            event.preventDefault();
            setOpen(true);
            setActive((current) => current <= 0 ? 0 : current - 1);
          } else if (event.key === "Enter" && open && active >= 0 && matches[active]) {
            event.preventDefault();
            choose(matches[active]);
          } else if (event.key === "Escape") {
            setOpen(false);
            setActive(-1);
          }
        }}
        maxLength={220}
        placeholder={t("company_service_description", "Procedure description")}
        required
      />
      {open && matches.length ? (
        <ul id={listId} role="listbox" className="absolute z-30 mt-1 max-h-64 w-full overflow-y-auto rounded-md border border-slate-200 bg-white py-1 shadow-lg">
          {matches.map((option, index) => (
            <li
              id={`${listId}-${index}`}
              key={option}
              role="option"
              aria-selected={index === active}
              className={`cursor-pointer px-3 py-2 text-sm ${index === active ? "bg-emerald-50 text-emerald-900" : "text-slate-700 hover:bg-slate-50"}`}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(option)}
            >
              {option}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
