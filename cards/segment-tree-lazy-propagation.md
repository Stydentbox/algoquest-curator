---
technique: "Дерево отрезков с отложенным распространением (lazy propagation): обновление на отрезке + запрос на отрезке"
aliases: ["segment tree lazy propagation range update range query", "segment tree with lazy propagation", "arbore de intervale cu propagare leneșă"]
tags: ["data structures", "segment tree", "lazy propagation"]
prerequisites: ["дерево отрезков (точечное обновление)", "рекурсия", "push-down / отложенные метки", "ассоциативная операция"]
difficulty_range: [1700, 2100]
representative_problems: ["1477/B"]
prerequisite_techniques: ["segment-tree-point-update"]
next_steps: []
alternatives: ["treap", "sqrt-decomposition"]
source: "open-r1/codeforces"
license: "CC BY 4.0"
lang_primary: "ru"
needs_editorial: false
---

## Идея
Расширение дерева отрезков, которое поддерживает не только запрос на отрезке, но и
**изменение всех элементов отрезка** за O(log n). Узел хранит агрегат (например, сумму),
а отложенное изменение на поддереве копится в **lazy-метке** этого узла и не спускается
вниз, пока не понадобится. Перед спуском в детей метка **проталкивается** (push-down):
применяется к агрегатам детей и переносится в их метки. Так каждый запрос/обновление
затрагивает O(log n) узлов.

## Когда применять
- В условии есть **обновление на отрезке** (присваивание, прибавление) + **запрос на
  отрезке** (сумма, min/max), `n, q` до ~2·10⁵.
- Точечного дерева отрезков не хватает: меняется сразу целый диапазон.
- В 1477/B приём нужен для симуляции операций в обратном порядке: на каждом шаге берётся
  **сумма единиц на отрезке** (range query on sum), и по строгому большинству весь отрезок
  **присваивается** в 0 или 1 (range assignment) — ровно две операции, реализуемые
  lazy-деревом, итог O((q + n) log n).

## Как это звучит в условии
- «Прибавить число всем элементам с l по r и спрашивать наибольшее на участке».
- «Заменить все значения на участке одним и тем же числом, затем узнать сумму».
- «Включать и выключать лампы целыми участками и считать горящие».

## Идиома (эталон)
```cpp
// Lazy segment tree: присваивание на отрезке (range assign) + сумма на отрезке.
// 1-индексный корень = 1, узел node покрывает [lo, hi].
struct LazySeg {
    int n;
    vector<long long> sum;   // агрегат: сумма на отрезке узла
    vector<int> lazy;        // -1 = метки нет; иначе значение присваивания
    void init(int n_){ n=n_; sum.assign(4*n,0); lazy.assign(4*n,-1); }

    void apply(int node, int lo, int hi, int val){   // применить присваивание к узлу
        sum[node] = (long long)val * (hi - lo + 1);
        lazy[node] = val;
    }
    void push_down(int node, int lo, int hi){        // протолкнуть метку в детей
        if(lazy[node] == -1) return;
        int mid = (lo + hi) >> 1;
        apply(2*node,   lo,    mid, lazy[node]);
        apply(2*node+1, mid+1, hi,  lazy[node]);
        lazy[node] = -1;
    }
    void assign(int node, int lo, int hi, int l, int r, int val){
        if(r < lo || hi < l) return;                 // отрезок узла вне запроса
        if(l <= lo && hi <= r){ apply(node, lo, hi, val); return; }
        push_down(node, lo, hi);
        int mid = (lo + hi) >> 1;
        assign(2*node,   lo,    mid, l, r, val);
        assign(2*node+1, mid+1, hi,  l, r, val);
        sum[node] = sum[2*node] + sum[2*node+1];     // pull-up
    }
    long long query(int node, int lo, int hi, int l, int r){
        if(r < lo || hi < l) return 0;               // нейтральный элемент суммы
        if(l <= lo && hi <= r) return sum[node];
        push_down(node, lo, hi);
        int mid = (lo + hi) >> 1;
        return query(2*node, lo, mid, l, r)
             + query(2*node+1, mid+1, hi, l, r);
    }
};
```

## Краевые случаи
- **push-down обязателен** перед спуском в детей и в `assign`, и в `query`; пропуск даёт
  устаревшие агрегаты у потомков.
- **pull-up** (`sum[node] = ...`) — только после рекурсии в детей, и только если узел не
  покрыт целиком.
- Метка-«пусто» должна отличаться от валидного значения: для присваивания нулём нельзя
  использовать `0` как «нет метки» — здесь это `-1`.
- Для присваивания метка **перезаписывает** предыдущую (не суммируется); для прибавления —
  накапливается. Правило композиции меток зависит от операции.
- Переполнение: агрегат суммы держать в `long long`.
- 0- против 1-индексации входа; границы `[l, r]` включительны в этой идиоме.
- Размер массивов — `4*n` для безопасной рекурсивной разбивки.

## Прокси-оценки (estimate, не факт)
> Источник: `scripts/proxy_metrics.py` по эталонному решению. Оценки с конфаундерами;
> сравнивать только с однотипными решениями.
- скорость написания (прокси, estimate): `loc≈34, tokens≈436, unique_tokens≈45, boilerplate_share≈0.0` — самая объёмная идиома семейства (push-down + pull-up + композиция меток), писать дольше базового дерева отрезков.
- лёгкость отладки (прокси, estimate): `cyclomatic_estimate≈10` — выше остальных карточек; типичные ошибки — пропуск push-down и неверная композиция меток.

## Похожие задачи / следующий шаг
- [[1477-B]] — обратная симуляция: сумма на отрезке + присваивание отрезка по большинству.
- Предыдущий шаг графа: [[segment-tree-point-update]] — дерево отрезков без lazy.
- Следующий шаг: lazy с **прибавлением на отрезке** (range add) и составными метками;
  персистентное / неявное дерево отрезков.
