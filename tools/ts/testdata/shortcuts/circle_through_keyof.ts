// the type wanted for to is made from the variable itself
interface Routes { home: { path: string; /** @deprecated use link */ to?: keyof typeof routes } }
function define<const T extends Routes>(t: T): T { return t; }
export const routes = define({ home: { path: "/", to: undefined } });
