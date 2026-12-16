//! A finite, reviewed vocabulary; no resident-provided string is interpolated.
//! Every row is Ukrainian, Russian, English, Polish, Portuguese, German, Japanese.
pub(super) const CODES: [&str; 7] = ["uk", "ru", "en", "pl", "pt", "de", "ja"];
pub(super) type Words = [&'static str; 7];
pub(super) const DIARY: Words = [
    "Польові нотатки",
    "Полевые заметки",
    "Field notes",
    "Notatki terenowe",
    "Notas de campo",
    "Feldnotizen",
    "観察日記",
];
pub(super) const GUIDE: Words = [
    "Короткий довідник",
    "Краткий справочник",
    "Pocket guide",
    "Poradnik kieszonkowy",
    "Guia de bolso",
    "Kurzratgeber",
    "ミニガイド",
];
pub(super) const PORTFOLIO: Words = [
    "Майстерня ескізів",
    "Мастерская эскизов",
    "Sketch studio",
    "Pracownia szkiców",
    "Ateliê de esboços",
    "Skizzenatelier",
    "スケッチ工房",
];
pub(super) const CLUB: Words = [
    "Клуб двох поглядів",
    "Клуб двух взглядов",
    "Two views club",
    "Klub dwóch spojrzeń",
    "Clube de duas perspetivas",
    "Zwei-Blickwinkel-Club",
    "二つの視点の会",
];
pub(super) const NOTE: Words = [
    "Запис на сьогодні. Хочу спробувати такий підхід:",
    "Запись на сегодня. Хочу попробовать такой подход:",
    "Today’s note. Here’s what I want to try:",
    "Dzisiejszy wpis. Chcę wypróbować taki pomysł:",
    "Nota de hoje. Quero experimentar esta ideia:",
    "Heute im Notizbuch. Das möchte ich ausprobieren:",
    "今日のメモ。試してみたいこと：",
];
pub(super) const CHECK: Words = [
    "З чого почати",
    "С чего начать",
    "Where to start",
    "Od czego zacząć",
    "Por onde começar",
    "Erste Schritte",
    "はじめの一歩",
];
pub(super) const COMPARE: Words = [
    "Як перевірити",
    "Как проверить",
    "How to check",
    "Jak to sprawdzić",
    "Como verificar",
    "Gegenprobe",
    "確かめ方",
];
pub(super) const STUDY: Words = [
    "Задум пробної роботи",
    "Замысел пробной работы",
    "Proposed study",
    "Pomysł na próbę",
    "Proposta de estudo",
    "Entwurf einer Studie",
    "習作の構想",
];
pub(super) const CHOOSE: Words = [
    "Відкрийте завдання для однієї з двох ролей. Це вправа, не запис на зустріч.",
    "Откройте задание для одной из двух ролей. Это упражнение, не запись на встречу.",
    "Choose a role to reveal a challenge. This is an exercise, not a booking.",
    "Wybierz rolę, aby otworzyć zadanie. To ćwiczenie, nie zapis na spotkanie.",
    "Escolha um papel para ver o desafio. É um exercício, não uma inscrição.",
    "Wähle eine Rolle für deine Aufgabe. Dies ist eine Übung, keine Anmeldung.",
    "役割を選ぶと課題が開きます。練習用で、参加登録ではありません。",
];
pub(super) const MAKER: Words = [
    "Придумую варіант",
    "Предлагаю вариант",
    "I’ll design",
    "Tworzę",
    "Vou criar",
    "Ich entwerfe",
    "作ってみる",
];
pub(super) const READER: Words = [
    "Шукаю слабке місце",
    "Ищу слабое место",
    "I’ll challenge it",
    "Szukam słabych punktów",
    "Vou questionar",
    "Ich prüfe",
    "見直してみる",
];
pub(super) const IMAGE: Words = [
    "Ілюстрація з гри",
    "Иллюстрация из игры",
    "Game illustration",
    "Ilustracja z gry",
    "Ilustração do jogo",
    "Spielillustration",
    "ゲーム内の風景",
];
pub(super) const ONE: Words = [
    "Залиште одну деталь. Без чого задум перестає працювати?",
    "Оставьте одну деталь. Без чего замысел перестаёт работать?",
    "Keep just one detail. What can’t the idea do without?",
    "Zostaw jeden szczegół. Bez czego pomysł przestaje działać?",
    "Deixe só um pormenor. Sem o que é que a ideia deixa de funcionar?",
    "Lass nur ein Detail stehen. Ohne was funktioniert die Idee nicht mehr?",
    "一つだけ残すなら何ですか。何が欠けると成立しませんか。",
];
pub(super) const NEW: Words = [
    "Погляньте очима новачка. Який перший крок потребує пояснення?",
    "Посмотрите глазами новичка. Какой первый шаг требует пояснения?",
    "Look through a beginner’s eyes. Which first step needs an explanation?",
    "Spójrz oczami osoby początkującej. Który krok wymaga wyjaśnienia?",
    "Pense num principiante. Que passo precisa de explicação?",
    "Betrachte es als Neuling. Welcher erste Schritt braucht eine Erklärung?",
    "初めての人の立場で、どの手順に説明が必要か考えてみてください。",
];
pub(super) const QUIET: Words = [
    "Приберіть слова. Що можна пояснити лише формою?",
    "Уберите слова. Что можно объяснить одной формой?",
    "Take away the words. What can shape alone explain?",
    "Usuń słowa. Co można wyjaśnić samym kształtem?",
    "Retire as palavras. O que pode explicar só com a forma?",
    "Lass die Worte weg. Was erklärt die Form allein?",
    "言葉を使わず、形だけで何が伝わりますか。",
];
pub(super) const TWO: Words = [
    "Зробіть другий варіант, змінивши лише порядок. Який зрозуміліший?",
    "Сделайте второй вариант, изменив только порядок. Какой понятнее?",
    "Try a second version changing only the order. Which is clearer?",
    "Zmień tylko kolejność. Która wersja jest czytelniejsza?",
    "Mude apenas a ordem. Qual é a versão mais clara?",
    "Ändere nur die Reihenfolge. Welche Version ist verständlicher?",
    "順番だけを変えた案と比べて、どちらが分かりやすいですか。",
];
pub(super) const SMALL: Words = [
    "Уявіть, що є лише хвилина. Що можна пропустити?",
    "Представьте, что есть только минута. Что можно пропустить?",
    "Suppose you have only a minute. What can you skip?",
    "Masz tylko minutę. Co można pominąć?",
    "Imagine que só tem um minuto. O que pode omitir?",
    "Du hast nur eine Minute. Was lässt sich weglassen?",
    "一分しかないとしたら、何を省けますか。",
];
pub(super) const SOUND: Words = [
    "Прочитайте задум уголос. Де захочеться зробити паузу?",
    "Прочитайте замысел вслух. Где захочется сделать паузу?",
    "Read the idea aloud. Where do you want to pause?",
    "Przeczytaj pomysł na głos. Gdzie przyda się przerwa?",
    "Leia a ideia em voz alta. Onde faria uma pausa?",
    "Lies die Idee laut vor. Wo möchtest du innehalten?",
    "案を声に出して読むと、どこで一息つきたくなりますか。",
];
pub(super) const ANGLE1: Words = [
    "Суть",
    "Суть",
    "Essentials",
    "Sedno",
    "O essencial",
    "Das Wesentliche",
    "要点",
];
pub(super) const ANGLE2: Words = [
    "Перший крок",
    "Первый шаг",
    "First steps",
    "Pierwsze kroki",
    "Primeiros passos",
    "Erste Schritte",
    "第一歩",
];
pub(super) const ANGLE3: Words = [
    "Без слів",
    "Без слов",
    "Without words",
    "Bez słów",
    "Sem palavras",
    "Ohne Worte",
    "言葉なしで",
];
pub(super) const ANGLE4: Words = [
    "Друга версія",
    "Вторая версия",
    "Second take",
    "Druga wersja",
    "Segunda versão",
    "Zweite Fassung",
    "別案",
];
pub(super) const ANGLE5: Words = [
    "За хвилину",
    "За минуту",
    "One minute",
    "Jedna minuta",
    "Um minuto",
    "Eine Minute",
    "一分間",
];
pub(super) const ANGLE6: Words = [
    "Уголос",
    "Вслух",
    "Out loud",
    "Na głos",
    "Em voz alta",
    "Laut gelesen",
    "声に出して",
];
pub(super) const TECH: Words = [
    "Тихий інтерфейс",
    "Тихий интерфейс",
    "A quiet interface",
    "Cichy interfejs",
    "Interface discreta",
    "Eine leise Oberfläche",
    "静かな画面",
];
pub(super) const TECH_Q: Words = [
    "Як показати, що файл збережено, без звукового сигналу?",
    "Как показать, что файл сохранён, без звукового сигнала?",
    "How can we show a file was saved without a sound?",
    "Jak pokazać zapis pliku bez dźwięku?",
    "Como indicar que um ficheiro foi guardado sem usar som?",
    "Wie zeigt man ohne Ton, dass eine Datei gespeichert ist?",
    "音を使わずにファイルの保存を伝えるには？",
];
pub(super) const TECH_A: Words = [
    "Порівняти позначку й час збереження поруч із назвою.",
    "Сравнить галочку и время сохранения рядом с именем файла.",
    "Compare a check mark with a timestamp next to the file name.",
    "Porównać znacznik z godziną zapisu obok nazwy.",
    "Comparar um visto com a hora de gravação junto ao nome.",
    "Ein Häkchen mit einer Zeitangabe neben dem Dateinamen vergleichen.",
    "ファイル名の横にチェックを付けた案と保存時刻を出した案を比べる。",
];
pub(super) const LESSON: Words = [
    "Паперова математика",
    "Бумажная математика",
    "Paper maths",
    "Papierowa matematyka",
    "Matemática em papel",
    "Mathe aus Papier",
    "紙で学ぶ算数",
];
pub(super) const LESSON_Q: Words = [
    "Як пояснити чверть без цифр?",
    "Как объяснить четверть без цифр?",
    "How do you show a quarter without numbers?",
    "Jak pokazać ćwiartkę bez cyfr?",
    "Como mostrar um quarto sem algarismos?",
    "Wie zeigt man ein Viertel ohne Ziffern?",
    "数字を使わずに四分の一を表すには？",
];
pub(super) const LESSON_A: Words = [
    "Двічі скласти аркуш навпіл і зафарбувати одну частину.",
    "Дважды сложить лист пополам и закрасить одну часть.",
    "Fold a page in half twice and shade one section.",
    "Złożyć kartkę dwa razy na pół i zamalować jedną część.",
    "Dobrar uma folha ao meio duas vezes e pintar uma parte.",
    "Das Papier zweimal in der Mitte falten und ein Feld ausmalen.",
    "紙を半分に二度折り、一つの区画を塗る。",
];
pub(super) const CARE: Words = [
    "Зала очікування",
    "Зал ожидания",
    "Waiting room",
    "Poczekalnia",
    "Sala de espera",
    "Wartezimmer",
    "待合室",
];
pub(super) const CARE_Q: Words = [
    "Як стежити за чергою з тихого куточка?",
    "Как следить за очередью из тихого уголка?",
    "How can you follow the queue from a quiet corner?",
    "Jak śledzić kolejkę z cichego kąta?",
    "Como acompanhar a fila a partir de um canto sossegado?",
    "Wie behält man die Reihe von einer ruhigen Ecke aus im Blick?",
    "静かな隅の席から順番を確かめるには？",
];
pub(super) const CARE_A: Words = [
    "Намітити на плані крісла й перевірити, звідки видно табло.",
    "Наметить на плане кресла и проверить, откуда видно табло.",
    "Sketch the seats on a floor plan and check the view of the display.",
    "Narysować fotele na planie i sprawdzić widoczność tablicy.",
    "Desenhar as cadeiras na planta e verificar a visibilidade do painel.",
    "Sitze im Plan einzeichnen und die Sicht auf die Anzeige prüfen.",
    "見取り図に椅子を描き、どの席から表示板が見えるか調べる。",
];
pub(super) const ROUTE: Words = [
    "Останній поворот",
    "Последний поворот",
    "The last turn",
    "Ostatni zakręt",
    "A última curva",
    "Die letzte Kurve",
    "最後の曲がり角",
];
pub(super) const ROUTE_Q: Words = [
    "Як пояснити шлях від зупинки до входу?",
    "Как объяснить путь от остановки до входа?",
    "How do you describe the way from the bus stop to the entrance?",
    "Jak opisać drogę od przystanku do wejścia?",
    "Como indicar o caminho da paragem até à entrada?",
    "Wie erklärt man den Weg von der Haltestelle zum Eingang?",
    "停留所から入り口までの道を伝えるには？",
];
pub(super) const ROUTE_A: Words = [
    "Накидати схему з двома орієнтирами й позначити поворот.",
    "Набросать схему с двумя ориентирами и отметить поворот.",
    "Draw two landmarks on a sketch map and mark the turn.",
    "Naszkicować mapę z dwoma punktami orientacyjnymi i zaznaczyć zakręt.",
    "Desenhar dois pontos de referência e marcar a curva.",
    "Zwei Orientierungspunkte skizzieren und die Abzweigung markieren.",
    "目印を二つ描き、曲がり角に印を付ける。",
];
pub(super) const FOOD: Words = [
    "За одним столом",
    "За одним столом",
    "At one table",
    "Przy jednym stole",
    "À mesma mesa",
    "An einem Tisch",
    "同じ食卓で",
];
pub(super) const FOOD_Q: Words = [
    "Як показати в меню сезонні страви?",
    "Как выделить в меню сезонные блюда?",
    "How can a menu highlight seasonal dishes?",
    "Jak wyróżnić dania sezonowe w menu?",
    "Como destacar os pratos da época na ementa?",
    "Wie hebt man saisonale Gerichte auf der Karte hervor?",
    "メニューで旬の料理を目立たせるには？",
];
pub(super) const FOOD_A: Words = [
    "Порівняти окрему сторінку з маленькою позначкою біля назви.",
    "Сравнить отдельную страницу с маленькой пометкой рядом с названием.",
    "Compare a separate page with a small mark by each dish.",
    "Porównać osobną stronę z małym znakiem przy nazwie.",
    "Comparar uma página própria com um símbolo junto ao nome.",
    "Eine eigene Seite mit einem kleinen Zeichen am Namen vergleichen.",
    "専用のページと、料理名の横に小さな印を付けた案を比べる。",
];
pub(super) const CRAFT: Words = [
    "Речі на місцях",
    "Вещи на своих местах",
    "Everything in place",
    "Wszystko na miejscu",
    "Tudo no lugar",
    "Alles am Platz",
    "ものの定位置",
];
pub(super) const CRAFT_Q: Words = [
    "Як навести лад на робочій полиці?",
    "Как навести порядок на рабочей полке?",
    "How do you organise a work shelf?",
    "Jak uporządkować półkę roboczą?",
    "Como organizar a prateleira de trabalho?",
    "Wie ordnet man ein Arbeitsregal?",
    "作業棚を使いやすくするには？",
];
pub(super) const CRAFT_A: Words = [
    "Намалювати контури трьох речей і залишити місце між ними.",
    "Нарисовать контуры трёх вещей и оставить место между ними.",
    "Trace three objects, leaving a gap between them.",
    "Obrysować trzy przedmioty i zostawić między nimi odstępy.",
    "Traçar o contorno de três objetos, deixando espaço entre eles.",
    "Drei Gegenstände mit Abstand zueinander umzeichnen.",
    "三つの道具の輪郭を、間隔を空けてなぞる。",
];
pub(super) const ART: Words = [
    "Світло у вікні",
    "Свет в окне",
    "Window light",
    "Światło w oknie",
    "Luz na janela",
    "Licht am Fenster",
    "窓辺の光",
];
pub(super) const ART_Q: Words = [
    "Як передати вечір без зображення сонця?",
    "Как передать вечер без изображения солнца?",
    "How can you suggest evening without drawing the sun?",
    "Jak pokazać wieczór bez rysowania słońca?",
    "Como sugerir o fim do dia sem desenhar o sol?",
    "Wie zeigt man den Abend, ohne die Sonne zu zeichnen?",
    "太陽を描かずに夕暮れを表すには？",
];
pub(super) const ART_A: Words = [
    "Зіставити тепле вікно з холодним силуетом будинку.",
    "Сопоставить тёплое окно с холодным силуэтом дома.",
    "Contrast a warm window with the cool silhouette of a house.",
    "Zestawić ciepłe okno z chłodną sylwetką domu.",
    "Contrastar a luz quente da janela com a silhueta fria da casa.",
    "Ein warmes Fenster der kühlen Silhouette des Hauses gegenüberstellen.",
    "暖かい色の窓と寒色の家の輪郭を対比させる。",
];
pub(super) const LIST: Words = [
    "Важливий рядок",
    "Важная строка",
    "The line that matters",
    "Ważny wiersz",
    "A linha essencial",
    "Die wichtige Zeile",
    "大切な一行",
];
pub(super) const LIST_Q: Words = [
    "Як побачити наступний крок у довгому списку?",
    "Как увидеть следующий шаг в длинном списке?",
    "How can the next step stand out in a long list?",
    "Jak wyróżnić następny krok na długiej liście?",
    "Como destacar o próximo passo numa lista longa?",
    "Wie fällt der nächste Schritt in einer langen Liste auf?",
    "長いリストで次の作業を見つけやすくするには？",
];
pub(super) const LIST_A: Words = [
    "Винести нагору одну дію, решту згрупувати за темами.",
    "Вынести наверх одно действие, остальные сгруппировать по темам.",
    "Put one action at the top and group the rest by topic.",
    "Umieścić jedną czynność na górze i pogrupować resztę tematycznie.",
    "Destacar uma ação no topo e agrupar as restantes por tema.",
    "Eine Aufgabe oben platzieren und den Rest nach Themen ordnen.",
    "一つを先頭に置き、残りをテーマ別にまとめる。",
];
pub(super) const PLACE: Words = [
    "Місце для паузи",
    "Место для паузы",
    "A place to pause",
    "Miejsce na przerwę",
    "Lugar de pausa",
    "Ein Platz für eine Pause",
    "ひと休みの場所",
];
pub(super) const PLACE_Q: Words = [
    "Де поставити лавку в маленькому дворі?",
    "Где поставить скамейку в маленьком дворе?",
    "Where would a bench fit in a small courtyard?",
    "Gdzie ustawić ławkę na małym podwórku?",
    "Onde colocar um banco num pátio pequeno?",
    "Wo passt eine Bank in einen kleinen Hof?",
    "小さな中庭のどこにベンチを置きますか。",
];
pub(super) const PLACE_A: Words = [
    "Накреслити стежки й знайти затінок, не перекриваючи прохід.",
    "Начертить дорожки и найти тень, не перекрывая проход.",
    "Sketch the paths and look for shade without blocking the way.",
    "Narysować ścieżki i znaleźć cień bez blokowania przejścia.",
    "Desenhar os caminhos e procurar sombra sem bloquear a passagem.",
    "Wege skizzieren und Schatten suchen, ohne einen Weg zu versperren.",
    "小道を描き、通路をふさがない日陰を探す。",
];
pub(super) const MUSIC: Words = [
    "Пауза між нотами",
    "Пауза между нотами",
    "Between the notes",
    "Pauza między nutami",
    "Pausa entre notas",
    "Pause zwischen Tönen",
    "音と音の間",
];
pub(super) const MUSIC_Q: Words = [
    "Чи можна змінити настрій мелодії однією паузою?",
    "Можно ли изменить настроение мелодии одной паузой?",
    "Can a single pause change the mood of a tune?",
    "Czy jedna pauza może zmienić nastrój melodii?",
    "Pode uma pausa mudar o ambiente de uma melodia?",
    "Kann eine einzige Pause die Stimmung einer Melodie ändern?",
    "休符一つで曲の雰囲気は変わりますか。",
];
pub(super) const MUSIC_A: Words = [
    "Простукати короткий ритм двічі, вдруге зупинитися перед останнім ударом.",
    "Простучать короткий ритм дважды, во второй раз остановиться перед последним ударом.",
    "Tap a short rhythm twice, pausing before the last beat the second time.",
    "Wystukać rytm dwa razy i za drugim razem zrobić pauzę przed ostatnim uderzeniem.",
    "Bater um ritmo duas vezes, na segunda fazendo uma pausa antes da última batida.",
    "Einen Rhythmus zweimal klopfen, beim zweiten Mal vor dem letzten Schlag pausieren.",
    "短いリズムを二度たたき、二度目は最後の一拍の前で間を取る。",
];
pub(super) const CARDS: Words = [
    "Картки для вправи",
    "Карточки для упражнения",
    "Practice cards",
    "Karty ćwiczeń",
    "Cartões de exercício",
    "Übungskarten",
    "練習カード",
];
pub(super) const PICK: Words = [
    "Оберіть роль",
    "Выберите роль",
    "Pick a role",
    "Wybierz rolę",
    "Escolha um papel",
    "Rolle wählen",
    "役割を選ぶ",
];
pub(super) const DRAW: Words = [
    "Зробіть ескіз",
    "Сделайте набросок",
    "Make a sketch",
    "Zrób szkic",
    "Faça um esboço",
    "Skizzieren",
    "スケッチする",
];
pub(super) const TRIM: Words = [
    "Приберіть деталь",
    "Уберите деталь",
    "Drop one detail",
    "Usuń szczegół",
    "Retire um detalhe",
    "Ein Detail entfernen",
    "一つ省く",
];
pub(super) const FIRST: Words = [
    "Позначте початок",
    "Отметьте начало",
    "Mark the start",
    "Zaznacz początek",
    "Marque o início",
    "Anfang markieren",
    "始点に印を付ける",
];
pub(super) const SHAPE: Words = [
    "Додайте символ",
    "Добавьте символ",
    "Add an icon",
    "Dodaj symbol",
    "Adicione um símbolo",
    "Symbol ergänzen",
    "記号を足す",
];
pub(super) const REORDER: Words = [
    "Змініть порядок",
    "Измените порядок",
    "Swap the order",
    "Zmień kolejność",
    "Mude a ordem",
    "Reihenfolge ändern",
    "順番を変える",
];
pub(super) const CUT: Words = [
    "Скоротіть удвічі",
    "Сократите вдвое",
    "Cut it in half",
    "Skróć o połowę",
    "Reduza a metade",
    "Halbieren",
    "半分にする",
];
pub(super) const VOICE: Words = [
    "Назвіть уголос",
    "Назовите вслух",
    "Name it aloud",
    "Nazwij na głos",
    "Diga em voz alta",
    "Laut benennen",
    "声に出して言う",
];
