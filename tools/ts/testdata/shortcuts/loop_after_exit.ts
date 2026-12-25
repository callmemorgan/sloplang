// the same with a loop that comes first
type Conn = { state: "open"; id: number } | { state: "closed"; id?: string } | null;
declare function exit(code: number): never; declare let retry: boolean; declare const verbose: boolean; declare function log(...x: unknown[]): void;
export function main(conn: Conn, args: string[]) {
  log("stopped");
  exit(1);
  while (retry) { log("again"); }
  if (verbose) log("left");
  log(conn?.id);
}
