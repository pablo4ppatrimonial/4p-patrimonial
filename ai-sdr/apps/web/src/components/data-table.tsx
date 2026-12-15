import type { ReactNode } from "react";

import { Card } from "./ui";

export type Column<T> = { header: string; cell: (row: T) => ReactNode; className?: string };

/** Tabela simples para listas da API. */
export function DataTable<T extends { id: string }>({
  rows,
  columns,
  total,
}: {
  rows: T[];
  columns: Column<T>[];
  total: number;
}) {
  return (
    <Card className="overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-white/5 text-xs uppercase tracking-wider text-zinc-500">
            <tr>
              {columns.map((c) => (
                <th key={c.header} scope="col" className={`px-4 py-3 font-medium ${c.className ?? ""}`}>
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {rows.map((row) => (
              <tr key={row.id} className="hover:bg-white/[0.02]">
                {columns.map((c) => (
                  <td key={c.header} className={`px-4 py-3 text-zinc-300 ${c.className ?? ""}`}>
                    {c.cell(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {total > rows.length && (
        <p className="border-t border-white/5 px-4 py-2 text-xs text-zinc-500">
          Mostrando os {rows.length} mais recentes de {total}.
        </p>
      )}
    </Card>
  );
}
