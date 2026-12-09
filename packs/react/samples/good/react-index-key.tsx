export const L = ({ xs }: { xs: { id: string; t: string }[] }) => <ul>{xs.map((x) => <li key={x.id}>{x.t}</li>)}</ul>;
