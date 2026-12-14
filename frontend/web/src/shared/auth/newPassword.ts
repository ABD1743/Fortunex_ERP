export const MIN_PASSWORD = 12;

export interface NewPassword {
  password: string;
  again: string;
}

/** Long enough and typed the same twice. The server has the last word. */
export const isUsable = ({ password, again }: NewPassword): boolean => password.length >= MIN_PASSWORD && password === again;
