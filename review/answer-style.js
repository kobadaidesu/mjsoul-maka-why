export const choices = {
  length: {
    簡潔: "200字以内で。",
    標準: "根拠を短く添えて。",
    詳細: "根拠と他の選択肢も詳しく。",
  },
  level: {
    初心者: "専門用語はやさしく説明。",
    中級者: "麻雀用語はそのまま使う。",
    上級者: "基礎説明を省き分岐条件まで示す。",
  },
  tone: {
    フランク: "気軽な話し言葉で。",
    丁寧: "です・ます調で。",
    プロ雀士風: "対局の検討会のように読みと根拠を端的に。",
  },
  focus: {
    総合: "",
    牌効率: "向聴数と受け入れを重視。",
    押し引き: "他家の動きと安全度を重視。",
    打点: "役と打点の見込みを重視。",
  },
};

export const defaults = {
  length: "簡潔",
  level: "中級者",
  tone: "丁寧",
  focus: "総合",
  custom: "",
};

export function normalizeStyle(values) {
  const style = { ...defaults };
  for (const [key, options] of Object.entries(choices)) {
    if (typeof values?.[key] === "string" && Object.hasOwn(options, values[key]))
      style[key] = values[key];
  }
  if (typeof values?.custom === "string") style.custom = values.custom.trim().slice(0, 500);
  return style;
}

export function stylePrompt(style) {
  const instructions = Object.entries(choices)
    .map(([key, options]) => options[style[key]])
    .join("");
  const base = "結論から。前置きとまとめは省き、打牌の比較では自分の打牌と推奨牌の違いを具体的に。";
  return base + instructions + (style.custom ? "\n追加の希望を優先：" + style.custom : "");
}
