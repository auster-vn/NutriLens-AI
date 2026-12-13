import Link from "next/link";
import { ExternalLink } from "lucide-react";
import { allergenList, labelSource } from "@/lib/label";

type Fact = { label: string; amount: string; basis?: string | null; calculation?: string | null };
type Reading = {
  allergens?: { present: string[]; possible: string[]; unknown: string[] } | null;
  introduction?: string | null;
  basis?: string | null;
  items: { name: string; citation?: number | null; facts: Fact[] }[];
  comparison?: string | null;
  note?: string | null;
};
export type ChatResult = {
  follow_up?: { food_key: string; nutrients: string[] } | null;
  route: string;
  product_evidence?: { barcode: string; version: string | null; source: string; stale: boolean } | null;
  answer: string;
  citations: { title: string; source_url?: string | null; snippet: string }[];
  abstained: boolean;
  partial?: boolean;
  nutrition?: Reading | null;
  explanation?: string | null;
};

function Reference({ id, n }: { id: string; n: number }) {
  return (
    <a className="reference" href={`#${id}-${n}`} aria-label={`Xem nguồn ${n}`}>
      [{n}]
    </a>
  );
}

function Paragraphs({ text, id, count }: { text: string; id: string; count: number }) {
  return text
    .split(/\n\s*\n/)
    .flatMap((block) => {
      if (block.length < 215) return [block];
      // Keep decimals and trailing reference markers attached to their sentence.
      return block.split(/(?<=[.!?])\s+(?=[A-ZÀ-ỸĐ])/u).reduce<string[]>((lines, line) => {
        if (!lines.length || lines.at(-1)!.length > 135) lines.push(line);
        else lines[lines.length - 1] += " " + line;
        return lines;
      }, []);
    })
    .map((p, i) => (
      <p key={i}>
        {p.split(/(\[\d+\])/).map((part, j) => {
          const n = Number(/^\[(\d+)\]$/.exec(part)?.[1]);
          return n > 0 && n <= count ? <Reference key={j} id={id} n={n} /> : part;
        })}
      </p>
    ));
}

function Nutrition({ reading, id }: { reading: Reading; id: string }) {
  const { basis, items, comparison, note } = reading;
  const parallel =
    items.length > 1 &&
    items.every(
      (item) =>
        item.facts.length === 1 && item.facts[0].label === items[0].facts[0].label && !item.facts[0].basis,
    );
  const single = items.length === 1 && items[0].facts.length === 1;
  const name = (item: Reading["items"][number]) => (
    <>
      {item.name}
      {item.citation && (
        <>
          {" "}
          <Reference id={id} n={item.citation} />
        </>
      )}
    </>
  );
  const calculations = items.flatMap((item) =>
    item.facts.filter((f) => f.calculation).map((f) => ({ name: item.name, ...f })),
  );
  return (
    <>
      {parallel ? (
        <>
          <p className="portion">
            {items[0].facts[0].label} · {basis}
          </p>
          <dl className="nutrients compare-values">
            {items.map((item, i) => (
              <div key={i}>
                <dt>{name(item)}</dt>
                <dd>{item.facts[0].amount}</dd>
              </div>
            ))}
          </dl>
        </>
      ) : (
        <>
          {basis && <p className="portion">{basis}</p>}
          {items.map((item, i) => (
            <div className="food-reading" key={i}>
              <h3>{name(item)}</h3>
              <dl className={single ? "nutrients single-value" : "nutrients"}>
                {item.facts.map((fact, j) => (
                  <div key={j}>
                    <dt>
                      {fact.label}
                      {fact.basis && (
                        <small>
                          {fact.basis.startsWith("mỗi") ? " " : " trên "}
                          {fact.basis}
                        </small>
                      )}
                    </dt>
                    <dd>{fact.amount}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </>
      )}
      {comparison && <p className="difference">{comparison}</p>}
      {note && <p className="reading-note">{note}</p>}
      {!!calculations.length && (
        <details className="calculation">
          <summary>Cách tính</summary>
          {calculations.map((fact, i) => (
            <p key={i}>
              {items.length > 1 && <span>{fact.name} · </span>}
              {fact.label}
              <br />
              {fact.calculation}
            </p>
          ))}
        </details>
      )}
    </>
  );
}

export function Answer({ result, id }: { result: ChatResult; id: string }) {
  const { nutrition, answer, explanation, product_evidence: label, citations } = result;
  const allergens = nutrition?.allergens;
  const structured = !!(nutrition?.items.length || allergens);
  const text = structured ? explanation : answer;
  const hasSources = label || citations.length > 0;
  return (
    <div className={hasSources ? "response with-sources" : "response"}>
      <div className="answer-text">
        {(result.partial || result.abstained) && (
          <p className="answer-status">
            {result.partial ? "Có dữ liệu cho một phần câu hỏi" : "Chưa đủ thông tin"}
          </p>
        )}
        {label?.stale && (
          <p className="answer-status">Đây là bản lưu cũ. Hãy đối chiếu với bao bì trước khi dùng.</p>
        )}
        {nutrition?.introduction && (
          <Paragraphs text={nutrition.introduction} id={id} count={citations.length} />
        )}
        {!!nutrition?.items.length && <Nutrition reading={nutrition} id={id} />}
        {allergens && (
          <>
            {!!allergens.present.length && (
              <p>
                Nhãn ghi <strong>có chứa {allergenList(allergens.present)}</strong>.
              </p>
            )}
            {!!allergens.possible.length && (
              <p>
                Nhãn ghi <strong>có thể chứa {allergenList(allergens.possible)}</strong>.
              </p>
            )}
            {!!allergens.unknown.length && (
              <p>Nhãn chưa đủ thông tin để xác nhận {allergenList(allergens.unknown)}.</p>
            )}
          </>
        )}
        {text && (
          <>
            {structured && <h3>Thông tin chung</h3>}
            <Paragraphs text={text} id={id} count={citations.length} />
          </>
        )}
        {result.abstained && !label && result.route === "product" && (
          <Link className="reading-link" href="/scan">
            Quét mã vạch
          </Link>
        )}
      </div>
      {hasSources && (
        <aside className="answer-sources">
          {label && (
            <div className="source-label">
              <h3>Nhãn sản phẩm</h3>
              <Link href={`/product/${label.barcode}${label.version ? "?version=" + label.version : ""}`}>
                {label.barcode}
              </Link>
              <small>
                {labelSource(label.source)}
                {label.version && " · " + label.version.slice(0, 8)}
              </small>
              <Link
                href={`/compare?barcode=${label.barcode}${label.version ? "&version=" + label.version : ""}`}
              >
                So sánh với nhãn khác
              </Link>
            </div>
          )}
          {!!citations.length && (
            <>
              <h3>Nguồn trích dẫn</h3>
              <ol>
                {citations.map((source, i) => (
                  <li id={`${id}-${i + 1}`} key={i} tabIndex={-1}>
                    {source.source_url && /^https?:\/\//i.test(source.source_url) ? (
                      <a href={source.source_url} target="_blank" rel="noopener noreferrer">
                        <span>
                          {nutrition?.items.some(
                            (item) => item.citation === i + 1 && source.title.startsWith(item.name + " · "),
                          )
                            ? source.title.slice(source.title.indexOf(" · ") + 3)
                            : source.title}
                        </span>{" "}
                        <ExternalLink size={13} aria-hidden />
                      </a>
                    ) : (
                      source.title
                    )}
                    {source.snippet && (
                      <details>
                        <summary>Đọc đoạn trích</summary>
                        <blockquote>{source.snippet}</blockquote>
                      </details>
                    )}
                  </li>
                ))}
              </ol>
            </>
          )}
        </aside>
      )}
    </div>
  );
}
