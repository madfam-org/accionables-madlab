/**
 * What to log when a write that carries a person's data fails.
 *
 * Database errors can quote the values they were given, so this keeps only the
 * parts that identify the fault: the error's type, the driver's code and the
 * table, column or constraint.
 */
export interface DbErrorSummary {
  errorType: string;
  code?: string;
  table?: string;
  column?: string;
  constraint?: string;
}

export function describeDbError(error: unknown): DbErrorSummary {
  const outer = error as { name?: string; cause?: unknown } | null | undefined;
  // Drizzle wraps the driver's error in `cause`.
  const driver = (outer?.cause ?? outer) as
    | { code?: string; table?: string; column?: string; constraint?: string }
    | null
    | undefined;

  return {
    errorType: error instanceof Error ? error.constructor.name : typeof error,
    code: driver?.code,
    table: driver?.table,
    column: driver?.column,
    constraint: driver?.constraint,
  };
}
