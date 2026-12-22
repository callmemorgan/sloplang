// Text, entities, names with dashes and nested expressions.
const Row = <T extends object>({ items, ...rest }: Props<T>) =>
  <>
    <ns:tag data-id="a &amp; b" on-click={() => <b>go</b>} {...rest} checked title='it
is' />
    {/* a comment */}
    {items.map((item, i) => <List.Item<T> key={i} render=<i/>>text {item.name} more</List.Item>)}
    <this.Part />
    plain text &nbsp;

  </>;
const cmp = a < b, arrow = <T,>(x: T) => x;
