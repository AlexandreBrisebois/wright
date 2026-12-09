export const L = ({ xs }: { xs: string[] }) => <ul>{xs.map((x, index) => <li key={index}>{x}</li>)}</ul>;
