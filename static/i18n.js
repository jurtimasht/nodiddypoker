// NoDiddyPoker — язык сайта: English (основной) или русский.
// Как работает: страницы пишут тексты по-английски (и сервер тоже), а этот файл в режиме RU
// сам заменяет на экране всё, что знает: по словарю (точная фраза) и по шаблонам (фраза с ником или суммой).
// Переключение без перезагрузки: у каждого текста запоминаем английский оригинал и можем вернуть его.
// Не переводим то, что пишут люди: всё внутри элементов с атрибутом data-notr (чат, новости владельца, ники).
// Выбор хранится в этом браузере (localStorage "poker-lang") — общий для лобби и стола. Переключатель — только в лобби
// (и в админке); открытые окна столов переключаются сами, без перезагрузки (событие storage + BroadcastChannel).
(() => {
  const KEY = "poker-lang";
  let lang = "en";
  try { lang = localStorage.getItem(KEY) === "ru" ? "ru" : "en"; } catch (e) {}

  // ---------- словарь: английская фраза → русская ----------
  // Покерные слова, к которым все привыкли, оставлены английскими: Fold, Check, Call, Raise, Bet, All-in,
  // Blind, Hold'em, Omaha, Bomb Pot, Heads-up, MTT, Quick seat, BB.
  const RU = {
    // шапка, вкладки, меню
    "Home": "Главная", "Cash": "Кэш", "Lobby": "Лобби", "← Lobby": "← Лобби",
    "Sections": "Разделы", "players at tables": "игроков за столами",
    "📷 Change photo": "📷 Сменить фото", "🗑 Remove photo": "🗑 Убрать фото",
    "✎ Change nickname": "✎ Сменить ник", "🔑 Change password": "🔑 Сменить пароль",
    "🛠 Owner tools": "🛠 Для владельца", "Log out": "Выйти", "Language": "Язык",
    // вход
    "Log in": "Войти", "Create account": "Создать аккаунт", "Nickname": "Ник", "Password": "Пароль",
    "Invite code": "Код приглашения", "Ask the owner for it": "Спроси у владельца",
    "Pick a nickname (others see it at the table) and a password (6+ characters). Then you can log in from any device.":
      "Придумай ник (его видят за столом) и пароль (от 6 символов). Потом можно входить с любого устройства.",
    "Log in with your nickname and password — from any device.": "Входи по нику и паролю — с любого устройства.",
    "NoDiddyPoker": "NoDiddyPoker", "NoDiddyPoker — Lobby": "NoDiddyPoker — Лобби", "NoDiddyPoker — Admin": "NoDiddyPoker — Админка",
    "Bad settings.": "Неверные настройки.", "Game must be Hold'em or Omaha.": "Игра — только Hold'em или Omaha.",
    "From 1 to 40 levels.": "От 1 до 40 уровней.", "Points: up to 10 whole numbers from 0 to 1,000.": "Очки: до 10 целых чисел от 0 до 1 000.",
    "Bots can only be added before the start.": "Ботов можно добавить только до старта.",
    "The tournament has already started.": "Турнир уже начался.", "The tournament is already over.": "Турнир уже закончился.",
    // полоса «сижу за столом»
    "You are seated at": "Ты сидишь за столом",
    "— hands keep going. Come back before your turn or you start sitting out.":
      "— раздачи идут. Вернись до своего хода, иначе начнёшь пропускать раздачи.",
    "Back to table": "Вернуться за стол",
    // Home
    "You": "Ты", "Edit profile": "Профиль", "leaderboard": "в рейтинге", "hands": "раздач",
    "in the lobby": "в лобби", "Lobby chat": "Чат лобби", "everyone sees it": "видят все",
    "Message to everyone in the lobby": "Сообщение всем в лобби", "Message everyone…": "Написать всем…", "Send": "Отправить",
    "No messages yet. Say hi — everyone in the lobby sees it.": "Пока пусто. Напиши привет — увидят все в лобби.",
    "Say hi to everyone": "Скажи всем привет", "Today": "Сегодня", "Yesterday": "Вчера",
    "Delete this message": "Удалить сообщение", "No connection — trying again…": "Нет связи — пробую снова…",
    "News": "Новости", "No news yet.": "Новостей пока нет.", "No news yet": "Новостей пока нет",
    "From the owner": "От владельца", "📌 From the owner": "📌 От владельца", "Leaderboard": "Рейтинг",
    // админка
    "🛠 Admin": "🛠 Админка", "Admin": "Админка", "› 🛠 Admin": "› 🛠 Админка", "· only you see this page": "· эту страницу видишь только ты", "🏆 Tournament admin": "🏆 Админка турниров", "› 🏆 Tournament admin": "› 🏆 Админка турниров", "Tournament admin": "Админка турниров",
    "· only tournament admins see this page": "· эту страницу видят только админы турниров", "🛠 Console": "🛠 Пульт", "Only tournament admins can open this page.": "Эту страницу могут открыть только админы турниров.",
    "Admin sections": "Разделы админки", "🏆 Tournaments": "🏆 Турниры", "👥 Players": "👥 Игроки", "📰 News": "📰 Новости",
    "🔑 Invite code": "🔑 Код приглашения", "⚙️ Site": "⚙️ Сайт", "No tournaments yet.": "Турниров пока нет.",
    "Back to that table": "К тому столу", "You're also playing": "Ты играешь и в", "Playing": "Играешь", "Open tournaments": "Открытые турниры",
    "Now": "Сейчас", "Coming up": "Скоро", "Drafts": "Черновики", "Finished": "Закончены",
    "Draft": "Черновик", "Registration": "Регистрация", "Running": "Идёт", "Paused": "Пауза", "Cancelled": "Отменён",
    "⚠ Updates are paused — see Admin › Site": "⚠ Обновления на паузе — см. Админка › Сайт",
    "⏳ The site will update when the tables are empty": "⏳ Сайт обновится, когда столы опустеют",
    "⚙ Installing the new version…": "⚙ Ставлю новую версию…",
    "⬆ A new version is ready — open Admin › Site to install it": "⬆ Готова новая версия — поставить: Админка › Сайт",
    // админка: турниры
    "＋ New tournament": "＋ Новый турнир", "players don't see these": "игроки их не видят", "not published": "не опубликован",
    "Open console": "Открыть пульт", "Publish": "Опубликовать", "Edit": "Изменить", "Copy": "Копия", "Results": "Итоги",
    "Hide results": "Скрыть итоги", "Delete this draft?": "Удалить этот черновик?", "Draft deleted.": "Черновик удалён.",
    "No tournaments yet — create one.": "Турниров пока нет — создай первый.",
    "Finished and cancelled tournaments can't be deleted — results stay in the history.": "Законченные и отменённые турниры не удаляются — итоги остаются в истории.",
    "Published — registration is open.": "Опубликовано — регистрация открыта.", "Saved as a draft.": "Сохранено как черновик.",
    "Another tournament is already open — finish or cancel it first.": "Уже открыт другой турнир — сначала закончи или отмени его.",
    "When I press Start": "Когда нажму Start", "At a set time": "В назначенное время", "Start from a template": "Начать с шаблона",
    "A template fills in everything below. You can change any field after.": "Шаблон заполнит всё ниже. Любое поле потом можно поменять.",
    "Basics": "Основное", "Name": "Название", "Game": "Игра", "Start": "Старт", "Date and time": "Дата и время",
    "Registration opens as soon as you publish.": "Регистрация откроется сразу после публикации.", "Max players": "Максимум игроков",
    "Stack and blinds": "Стек и блайнды", "Starting stack": "Стартовый стек", "Level length": "Длина уровня",
    "Same for every level": "Одна для всех уровней", "Blind structure": "Структура блайндов", "Lvl": "Ур.", "Starts": "Начало",
    "+ Level": "+ Уровень", "Reset to template": "Как в шаблоне", "Ante — every player pays it each hand.": "Анте платит каждый игрок в каждой раздаче.",
    "▲ Late registration and rebuys end here": "▲ Здесь заканчиваются поздняя регистрация и ребаи",
    "▲ Late registration ends here": "▲ Здесь заканчивается поздняя регистрация", "▲ Rebuys end here": "▲ Здесь заканчиваются ребаи",
    "Tables and entries": "Столы и вход", "Seats per table": "Мест за столом", "Late registration": "Поздняя регистрация",
    "Rebuys": "Ребаи", "until the end of level": "до конца уровня",
    "Only when you have 0 chips. You get the starting stack again.": "Только когда фишек 0. Даётся стартовый стек заново.",
    "Rewards": "Награды", "Points for places (MTT leaderboard)": "Очки за места (рейтинг MTT)",
    "🏆 The winner gets a trophy next to the nickname, and the win is posted to News.": "🏆 Победитель получает кубок у ника, а победа появляется в новостях.",
    "Test run": "Пробный запуск", "Add bots — to try the tournament alone or with 1–2 friends": "Добавить ботов — попробовать турнир одному или с 1–2 друзьями",
    "Bots:": "Ботов:", "A tournament with bots gives no points and no trophy.": "Турнир с ботами не даёт очков и кубка.",
    "Edit tournament": "Изменить турнир", "New tournament": "Новый турнир", "Draft — not saved yet": "Черновик — ещё не сохранён",
    "Expected length": "Ожидаемая длина", "Levels": "Уровни", "Stack": "Стек", "Ante from": "Анте с", "no ante": "без анте",
    "Late reg · rebuys": "Late reg · rebuys", "Winner gets": "Победителю", "test — no points": "пробный — без очков",
    "Publish — open registration": "Опубликовать — открыть регистрацию", "Save as draft": "Сохранить черновик", "Save draft": "Сохранить черновик",
    "Players will see it on the MTT tab right after you publish.": "Игроки увидят его на вкладке MTT сразу после публикации.",
    "Give the tournament a name.": "Дай турниру название.", "Pick the date and time.": "Выбери дату и время.",
    "No tournament is open.": "Открытого турнира нет.", "← Tournaments": "← Турниры", "Tournaments": "Турниры",
    "level length": "длина уровня", "paused": "пауза", "to next level": "до следующего уровня", "This is the last level": "Это последний уровень",
    "▶ Start now": "▶ Старт сейчас", "Start the tournament now?": "Начать турнир сейчас?", "Started.": "Турнир начался.",
    "⏸ Pause": "⏸ Пауза", "Paused.": "На паузе.", "▶ Resume": "▶ Продолжить", "Resumed.": "Продолжаем.", "⏭ Next level now": "⏭ Следующий уровень",
    "starting stack": "стартовый стек", "players left": "игроков осталось", "tables": "столов", "rebuys": "ребаев",
    "🕑 Registration is open.": "🕑 Регистрация открыта.", "🕑 No late registration.": "🕑 Поздней регистрации нет.",
    "Late registration extended.": "Поздняя регистрация продлена.", "🤖 Test tournament: bots play, no points.": "🤖 Пробный турнир: играют боты, без очков.",
    "+ 3 bots": "+ 3 бота", "Remove bots": "Убрать ботов", "registered": "записан", "Nobody has registered yet.": "Пока никто не записался.",
    "👁 opens that player's table. ✕ removes a player (asks first): their chips leave the game, place = next out.":
      "👁 открывает стол игрока. ✕ убирает игрока (сначала спросит): его фишки уходят из игры, место — как у следующего вылетевшего.",
    "Log": "Журнал", "Nothing yet.": "Пока пусто.", "Stop the tournament": "Остановить турнир",
    "Hands stop, nobody gets points. Can't be undone.": "Раздачи остановятся, очков никто не получит. Отменить нельзя.",
    "Hands stop, nobody gets prizes. Can't be undone.": "Раздачи остановятся, призов никто не получит. Отменить нельзя.",
    "Cancel tournament…": "Отменить турнир…", "Cancel tournament": "Отменить турнир", "Cancel the tournament?": "Отменить турнир?",
    "Keep playing": "Играть дальше", "Tournament cancelled.": "Турнир отменён.", "← All tournaments": "← Все турниры",
    "you": "ты", "· sitting out": "· отошёл", "soon": "скоро", "Tournament paused": "Турнир на паузе", "Tournament resumed": "Турнир продолжается",
    "Tournament cancelled": "Турнир отменён", "Tournament restored after a restart — the unfinished hand was cancelled": "Турнир восстановлен после перезапуска — незаконченная раздача отменена", "Bots are only allowed in test tournaments.": "Боты — только в пробных турнирах.",
    "At least 2 players are needed.": "Нужно хотя бы 2 игрока.", "This is already the last level.": "Это уже последний уровень.",
    "The tournament is not running.": "Турнир сейчас не идёт.", "The tournament is not paused.": "Турнир не на паузе.",
    "Only a draft can be changed.": "Менять можно только черновик.", "Only a draft can be deleted.": "Удалить можно только черновик.",
    "Only a draft can be opened.": "Открыть можно только черновик.", "No such tournament.": "Такого турнира нет.",
    "From 1 to 20 bots.": "От 1 до 20 ботов.", "Pick a level from the current one to the last.": "Выбери уровень от текущего до последнего.",
    "This player is not in the game.": "Этого игрока уже нет в игре.", "Bad start time.": "Неверное время старта.",
    // вкладка MTT и стол турнира
    "all times are your local time": "время — по твоим часам", "MTT points": "Очки MTT", "How it works": "Как это устроено",
    "Everyone starts with the": "Все начинают с", "same stack": "одинаковым стеком", ". Play chips only.": ". Фишки игровые, не деньги.",
    "Blinds and ante go up": "Блайнды и анте растут", "every level.": "с каждым уровнем.",
    "Lose all chips — you're out (or": "Проиграл все фишки — ты вылетел (или", "rebuy": "rebuy", "early on, if allowed).": "в начале, если разрешён).",
    "Last one standing wins the 🏆. Places give points.": "Последний оставшийся забирает 🏆. За места дают очки.",
    "Back to my table": "За мой стол", "hands keep going without you": "раздачи идут и без тебя", "you're out": "ты вылетел",
    "you get the starting stack again": "получишь стартовый стек заново", "today": "сегодня", "tomorrow": "завтра",
    "starts when the owner presses Start": "начнётся, когда владелец нажмёт Start", "no late reg": "без поздней регистрации",
    "no rebuys": "без ребаев", "✓ You're in": "✓ Ты записан", "Register": "Записаться", "Late register": "Записаться поздно",
    "Registration is closed": "Регистрация закрыта", "Unregister": "Отписаться", "by the owner": "по кнопке",
    "No tournaments planned. Ask Sanya to set one up!": "Турниров пока нет. Попроси Сашу устроить!",
    "No tournaments played yet.": "Турниров ещё не было.", "last level": "последний уровень",
    "🏆 Tournament over": "🏆 Турнир окончен", "wins!": "побеждает!", "Thanks for playing! You can watch the rest.": "Спасибо за игру! Можно досмотреть.",
    "Rebuys are still open — you get the starting stack again.": "Ребаи ещё открыты — получишь стартовый стек заново.",
    "Your cards are folded for you until you come back": "Пока не вернёшься, твои карты сбрасываются сами",
    "Rebuy done — you're back in.": "Rebuy сделан — ты снова в игре.", "Thanks for playing!": "Спасибо за игру!", "You": "Ты",
    // деньги в турнирах
    "ante from the start": "анте с первого уровня", "the start": "первого уровня",
    "Next Prize": "След. приз", "next lvl": "до ур.", "Avg. Stack": "Ср. стек", "Players Left": "Осталось", "MTT money": "Деньги MTT",
    "Won": "Выиграно", "Buy-in and prizes": "Бай-ин и призы", "Buy-in, $": "Бай-ин, $", "Buy-in, €": "Бай-ин, €", "✎ Edit": "✎ Править", "Saved.": "Сохранено.", "Prizes and places": "Призы и места", "🔒 locked": "🔒 нельзя менять",
    "Players are registered: blinds, stack, buy-in and prizes stay as they are.": "Игроки уже записались: блайнды, стек, бай-ин и призы остаются как есть.",
    "The tournament is running: blinds, stacks, buy-in and prizes can't change. To give more time to register, use \"Reopen until level\".": "Турнир идёт: блайнды, стеки, бай-ин и призы менять нельзя. Чтобы продлить регистрацию — «Открыть снова до уровня».",
    "Prizes, places and results can't be changed — they are the money history.": "Призы, места и итоги менять нельзя — это история денег.", "Currency": "Валюта", "Unknown currency.": "Неизвестная валюта.", "€ Euro": "€ евро", "$ Dollar": "$ доллар", "Only the sign changes: € or $.": "Меняется только знак: € или $.", "free": "бесплатно", "Prize pool": "Призовой фонд",
    "Every entry and every rebuy costs this. The prize pool is all of it together.": "Столько стоит каждый вход и каждый ребай. Призовой фонд — всё это вместе.",
    // PKO (Progressive Knockout)
    "PKO — Progressive Knockout": "PKO — Progressive Knockout (баунти)",
    "Half of every buy-in is a bounty on the player's head. Knock someone out: half of their bounty goes straight to your winnings, the other half is added to your own bounty. The winner also takes their own bounty.":
      "Половина каждого бай-ина — баунти на голове игрока. Выбил кого-то: половина его баунти сразу идёт в твой выигрыш, другая половина прибавляется к твоему баунти. Победитель забирает и своё баунти.",
    "Turn on to put half of every buy-in on the players' heads as bounties.": "Включи, чтобы половина каждого бай-ина стала баунти на голове игрока.",
    "⚠ PKO needs a buy-in.": "⚠ Для PKO нужен бай-ин.",
    "Every entry and every rebuy costs this: half goes to the prize pool, half is the bounty.": "Столько стоит каждый вход и каждый ребай: половина — в призовой фонд, половина — баунти.",
    "Bounty": "Баунти", "Your bounty": "Твоё баунти", "won": "выиграно",
    "· knock someone out: half of their bounty is yours right away, half is added to your bounty": "· выбил кого-то: половина его баунти сразу твоя, половина прибавляется к твоему баунти",
    "Paid places depend on how many enter: up to 3 — winner takes all, 4–6 — two places, 7–10 — three (50/30/20%), more — up to 9 places.":
      "Сколько мест получают призы, зависит от числа входов: до 3 — всё победителю, 4–6 — два места, 7–10 — три (50/30/20%), больше — до 9 мест.",
    "🏆 The winner gets a trophy next to the nickname, and the win is posted to News. The site only counts the money — friends settle up themselves.":
      "🏆 Победитель получает кубок у ника, а победа появляется в новостях. Сайт только считает деньги — рассчитываетесь вы сами.",
    "Prizes:": "Призы:", "you · no prize": "ты · без приза",
    "Last one standing wins the 🏆. The top places share the": "Последний оставшийся забирает 🏆. Верхние места делят", "prize pool": "призовой фонд",
    "(all the buy-ins).": "(все бай-ины).",
    "📌 Leaderboard": "📌 Рейтинг", "Players": "Игроки", "📌 Players": "📌 Игроки", "📌 Tournaments": "📌 Турниры",
    "This is a tournament table — register in the lobby (MTT tab).": "Это стол турнира — запишись в лобби (вкладка MTT).",
    "In a tournament you can't leave the table or rebuy here — use Sit out.": "В турнире нельзя встать или докупиться за столом — можно только отойти.",
    "Registration is closed.": "Регистрация закрыта.", "You are already registered.": "Ты уже записан.",
    "The tournament is full.": "Мест в турнире больше нет.", "You are not registered.": "Ты не записан.",
    "The tournament has started — you can't unregister now.": "Турнир уже начался — отписаться нельзя.",
    "Only players who are out can rebuy.": "Rebuy — только для вылетевших.", "Rebuys are closed.": "Rebuy уже закрыт.",
    "This tournament is not open.": "Этот турнир не открыт.", "Leave your cash table first.": "Сначала выйди из-за кэш-стола.",
    "Player": "Игрок", "Hands": "Раздачи", "Diddy leaderboard": "Рейтинг Дидди",
    "Bad beats": "Бэдбиты", "Sickest": "Рекорд", "Factor": "Фактор", "Diddy factor": "Дидди", "Diddy points": "Дидди-очки", "No bad beats yet": "Бэдбитов пока нет",
    "Pots won": "Выиграно банков", "Biggest pot": "Самый большой банк", "Profit": "Итог", "profit": "итог",
    "Crack a 69%+ favourite in an all-in — cash or tournament. The bigger the favourite, the more Diddy points.":
      "Переедь фаворита с 69%+ в олл-ине — в кэше или в турнире. Чем сильнее фаворит, тем больше Дидди-очков.",
    "No hands played yet.": "Ещё не сыграно ни одной раздачи.", "No hands played yet": "Ещё ни одной раздачи",
    "Show less": "Свернуть", "Online": "Онлайн", "At tables": "За столами", "In the lobby": "В лобби",
    "Nobody is online right now.": "Сейчас никого нет на сайте.",
    "Join": "Сесть", "Back": "Вернуться", "Full": "Мест нет", "Sit first": "Сесть",
    // Cash
    "Game": "Игра", "nobody yet": "пока никого", "you pick the buy-in when you sit": "бай-ин выбираешь, когда садишься",
    "Tables": "Столы", "One table at a time.": "Только за одним столом.",
    "New account": "Новый аккаунт", "Sign in": "Вход",
    // кэш-столы таблицей (редизайн 2026-11-28)
    "Good night": "Доброй ночи", "Good morning": "Доброе утро", "Good afternoon": "Добрый день", "Good evening": "Добрый вечер",
    "No tournament right now.": "Сейчас турнира нет.", "You are not at a table.": "Ты не за столом.", "Quick seat →": "Quick seat →", "All →": "Все →",
    "Live": "Идёт", "LIVE": "ИДЁТ", "Soon": "Скоро", "Overview": "Обзор", "Prizes": "Призы", "Structure": "Структура", "start by the owner": "старт по кнопке владельца",
    "Cash tables": "Кэш-столы", "All tables": "Все", "Who sits": "Кто сидит", "Seats": "Места",
    // статистика игрока у стола (pstats.js)
    "🏆 Tournament stats": "🏆 Турниры", "💵 Cash stats": "💵 Кэш", "· You": "· Ты", "Goes to showdown": "Доходит до вскрытия",
    "Wins at showdown": "Выигрывает вскрытие", "Your note": "Твоя заметка", "🔒 only you see it": "🔒 только тебе", "No hands yet": "Ещё нет раздач",
    "e.g. bluffs a lot on the river": "например: часто блефует на ривере", "Note saved — only you see it.": "Заметка сохранена — её видишь только ты.",
    // казино: блэкджек (сообщения сервера; кнопки Hit / Stand / Double / Split / Insure — по-английски и в RU)
    "Not enough balance.": "Не хватает баланса.", "This seat is taken.": "Это место занято.", "No such seat.": "Нет такого места.",
    "The table is full.": "Стол заполнен.", "You are not at this table.": "Ты не за этим столом.", "Bad request.": "Неверный запрос.",
    "Wait for the next round.": "Дождись следующего раунда.", "You are leaving this table.": "Ты уходишь из-за этого стола.",
    "Enter the bet as a whole number.": "Ставка — целым числом.", "Insurance is not offered now.": "Страховку сейчас не предлагают.",
    "You can't take a card.": "Карту взять нельзя.", "You can double only on two cards.": "Double — только на двух картах.",
    "You can't split this hand.": "Эту руку нельзя разделить.", "Choose your seat.": "Выбери своё место.",
    "You are not at this seat.": "Ты не на этом месте.", "You are already at another blackjack table.": "Ты уже за другим столом блэкджека.",
    "The table is being built. Come back soon.": "Стол ещё строится. Загляни позже.",
    // казино: лобби и стол (слова — из таблицы дизайнера; Hit / Stand / Double / Split / Insure — без перевода)
    "Casino": "Казино", "Bets": "Ставки", "Waiting for players": "Ждём игроков", "Between rounds": "Между раундами",
    "6 decks · Blackjack pays 3:2 · Dealer stands on soft 17 · Insurance pays 2:1": "6 колод · блэкджек платит 3:2 · крупье стоит на мягких 17 · страховка 2:1",
    // Le Diddy (слот, NDP Originals). Spin, Wild, Scatter, Bet — без перевода; названия игры и бонусов — тоже
    "ℹ Paytable": "ℹ Выплаты", "Paytable": "Таблица выплат", "Win": "Выигрыш", "Skip": "Пропустить", "Turbo": "Турбо",
    "Buy bonus": "Купить бонус", "Space — spin · click during a spin — skip": "Пробел — спин · клик во время спина — пропустить",
    "Your recent spins": "Твои последние спины", "No spins yet.": "Спинов пока нет.", "Replay": "Повтор",
    "Hunt spins": "Hunt-спины", "Spotlight spins": "Спины с прожектором", "Activate": "Включить", "Buy": "Купить", "Active": "Включено",
    "Each spin costs 3× and finds free spins much more often.": "Каждый спин стоит 3× и гораздо чаще даёт бесплатные спины.",
    "Each spin costs 50× and a spotlight lands every time.": "Каждый спин стоит 50×, и прожектор выпадает каждый раз.",
    "8 free spins. Gold squares stay until a spotlight uses them.": "8 бесплатных спинов. Золотые клетки ждут прожектора.",
    "12 free spins. Gold squares stay even after a spotlight.": "12 бесплатных спинов. Золотые клетки остаются и после прожектора.",
    "Hunt spins · 3× bet": "Hunt-спины · 3× ставки", "Spotlight spins · 50× bet": "Спины с прожектором · 50× ставки",
    "Back to normal spins": "Обычные спины", "Hunt spin": "Hunt-спин", "Spotlight spin": "Спин с прожектором",
    "Free spins!": "Бесплатные спины!", "Champagne pop!": "Шампанское!", "Safe!": "Сейф!", "The squares open again": "Клетки открываются снова",
    "BIG WIN": "БОЛЬШОЙ ВЫИГРЫШ", "MEGA WIN": "МЕГА ВЫИГРЫШ", "DIDDY WIN": "DIDDY ВЫИГРЫШ", "MAX WIN": "МАКС. ВЫИГРЫШ",
    "Gold chain": "Золотая цепь", "Microphone": "Микрофон", "Baby oil": "Детское масло", "Money stack": "Пачка денег",
    "Sunglasses": "Очки", "Spotlight": "Прожектор",
    "Pays for groups of 5 or more of the same symbol touching up, down, left or right, in times your bet. Winning symbols vanish and new ones fall in.":
      "Платят группы из 5+ одинаковых символов, соседних по горизонтали или вертикали, — во сколько раз больше ставки. Выигравшие символы исчезают, сверху падают новые.",
    "Wild joins any group.": "Wild подходит к любой группе.", "Every winning square turns gold.": "Каждая выигравшая клетка становится золотой.",
    "Spotlight: every gold square opens a Đ chip (bronze, silver or gold), a champagne pop or a safe.":
      "Прожектор: каждая золотая клетка открывает фишку Đ (бронза, серебро или золото), шампанское или сейф.",
    "Champagne pop multiplies all chips on the board.": "Шампанское умножает все фишки на поле.",
    "Safe banks the chips and the squares open again.": "Сейф забирает фишки, и клетки открываются снова.",
    "3 scatters: After Party, 8 free spins, gold stays until a spotlight uses it. 4: White Party, 12 free spins, gold stays for good. 5: Main Stage, 12 free spins with a spotlight every spin.":
      "3 scatter: After Party, 8 бесплатных спинов, золото ждёт прожектора. 4: White Party, 12 спинов, золото остаётся насовсем. 5: Main Stage, 12 спинов с прожектором на каждом.",
    "Before you spin, the server locks its secret seed and shows you only its fingerprint. Your browser adds its own secret. Together they decide the whole spin, bonus included. After the spin the server seed is shown, so anyone can replay it with the open rules (python slot.py proof.json).":
      "До спина сервер запечатывает свой секрет и показывает только его отпечаток. Твой браузер добавляет свой секрет. Вместе они решают весь спин, вместе с бонусом. После спина секрет сервера показывается, и любой может пересчитать спин по открытым правилам (python slot.py proof.json).",
    "Your seed for the next spin": "Твой секрет для следующего спина", "Last spin": "Последний спин", "Spin": "Spin",
    "Check the fingerprint": "Проверить отпечаток", "Buy for": "Купить за",
    "Next server seed for the spin (fingerprint)": "Секрет сервера для следующего спина (отпечаток)",
    "✗ The fingerprint differs from the one shown before your spin.": "✗ Отпечаток не тот, что был показан до спина.",
    "✓ The server seed matches the fingerprint shown before the spin.": "✓ Секрет сервера совпадает с отпечатком, который был до спина.",
    "✗ The server seed does not match the fingerprint.": "✗ Секрет сервера не совпадает с отпечатком.",
    "Le Diddy is closed.": "Le Diddy закрыт.", "This spin was played with older rules.": "Этот спин сыгран по старым правилам.",
    "Slot grid": "Поле слота",
    // Diddy Rush (NDP Originals): страница игры. Bet — покерное слово, без перевода; название игры — тоже
    "Diddy Rush is live — cross for a higher ×": "Diddy Rush уже здесь — беги за большим ×",
    "🛡 Fair": "🛡 Честность", "Difficulty": "Сложность", "Cash out": "Забрать", "Go": "Вперёд", "hop first": "сначала прыгни",
    "Easy": "Легко", "Medium": "Средне", "Hard": "Сложно", "Half the bet": "Половина ставки", "Double the bet": "Удвоить ставку",
    "Space — bet / go · Enter — cash out": "Пробел — ставка / вперёд · Enter — забрать",
    "Provably fair": "Честная игра", "Your recent runs": "Твои последние забеги", "No runs yet.": "Забегов пока нет.",
    "Place a bet to start": "Сделай ставку, чтобы начать", "Hit!": "Сбили!", "Verify": "Проверить", "Verify this run": "Проверить этот забег",
    "1 run": "1 забег", "· net": "· итог", "· best": "· лучший",
    "Before you bet, the server locks its secret seed and shows you only its fingerprint. Your browser adds its own secret. Together they decide on which lane a car comes — fixed before your first hop. After the run the server seed is revealed, and anyone can recompute it.":
      "До ставки сервер запечатывает свой секрет и показывает только его отпечаток. Твой браузер добавляет свой секрет. Вместе они решают, на какой полосе будет машина — ещё до первого прыжка. После забега секрет сервера открывается, и любой может всё пересчитать.",
    "Next server seed (fingerprint)": "Секрет сервера для следующего забега (отпечаток)", "Your seed for the next run": "Твой секрет для следующего забега",
    "New seed": "Новый секрет", "Last run": "Последний забег", "Server seed": "Секрет сервера", "Your seed": "Твой секрет", "Run": "Забег",
    "Could not check this run.": "Не получилось проверить этот забег.", "Open the site over https to verify here.": "Чтобы проверить здесь, открой сайт по https.",
    "✗ The server seed does not match the fingerprint shown before the bet.": "✗ Секрет сервера не совпадает с отпечатком, который был до ставки.",
    "✗ You were hit on a different lane than the seeds say.": "✗ Тебя сбили не на той полосе, что выходит из секретов.",
    "✗ The payout does not match the table.": "✗ Выплата не совпадает с таблицей.",
    "Unknown mode.": "Нет такого режима.", "Bad client seed.": "Неверный секрет браузера.", "The server seed changed. Try again.": "Секрет сервера сменился. Попробуй ещё раз.",
    "Finish your current run first.": "Сначала закончи текущий забег.", "That bet is too big.": "Слишком большая ставка.",
    "✗ The fingerprint differs from the one shown before your bet.": "✗ Отпечаток не тот, что был показан до ставки.",
    "✗ Your seed is not the one your browser sent.": "✗ Твой секрет не тот, что отправил браузер.", "Place a bet first.": "Сначала сделай ставку.",
    "Cross at least one lane first.": "Сначала перебеги хотя бы одну полосу.", "This run is already over.": "Этот забег уже закончен.",
    "Not enough chips on your balance.": "На балансе не хватает фишек.", "Diddy Rush is closed.": "Diddy Rush закрыт.",
    "Slow down a little.": "Чуть помедленнее.", "Something went wrong. Try again.": "Что-то пошло не так. Попробуй ещё раз.",
    // NDP Originals — витрина игр казино (название вкладки и игр не переводим)
    "players in NDP Originals": "игроков в NDP Originals", "Diddy Rush is on the way": "Diddy Rush уже в пути", "New": "Новое",
    "Our own house games. Play chips only — the house is a bot, the bragging rights are real.":
      "Наши собственные игры. Только игровые фишки — казино тут бот, а повод похвастаться настоящий.",
    "Coming soon": "Скоро", "Nobody playing": "Никто не играет", "More originals on the way": "Скоро будут ещё игры",
    "NDP Originals are closed.": "NDP Originals закрыты.", "98% RTP": "98% RTP",
    "Return to player: 98% of all bets come back as wins over time.": "Возврат игроку: 98% всех ставок со временем возвращаются выигрышами.",
    "The casino is closed.": "Казино закрыто.", "Dealer": "Крупье", "Place your bets": "Делайте ставки",
    "Shuffling… · new shoe": "Тасуем… · новый башмак", "The table is stopped": "Стол остановлен", "shoe left": "в башмаке", "discards": "сброс",
    "BLACKJACK PAYS 3 TO 2": "БЛЭКДЖЕК ПЛАТИТ 3 К 2", "DEALER STANDS ON SOFT 17 · INSURANCE PAYS 2 TO 1": "КРУПЬЕ СТОИТ НА МЯГКИХ 17 · СТРАХОВКА 2 К 1",
    "Sit here": "Сесть сюда", "Take this seat": "Сесть на это место", "your turn ·": "твой ход ·", "leaving": "уходит",
    "Deciding…": "Думает…", "Insured": "Застраховал", "No insurance": "Без страховки", "betting…": "ставит…",
    "Your seat": "Твоё место", "Leave this seat": "Встать с этого места", "Push": "Ничья",
    "WIN": "ВЫИГРЫШ", "LOSE": "ПРОИГРЫШ", "PUSH": "НИЧЬЯ", "BLACKJACK": "БЛЭКДЖЕК", "BUST": "ПЕРЕБОР",
    "Click a free seat to play.": "Нажми на свободное место, чтобы играть.", "The table is full — you are watching.": "Стол заполнен — ты смотришь.",
    "New shoe": "Новый башмак", "Shuffling…": "Тасуем…",
    "your seed goes into the shoe": "твой секрет идёт в башмак", "Your bet": "Твоя ставка", "Balance after:": "Останется:",
    "Clear": "Сбросить", "Place bet": "Поставить", "Bet placed": "Ставка сделана", "Bets close soon": "Скоро конец приёма ставок",
    "The round starts when everyone has bet": "Раунд начнётся, когда все поставят", "Take another seat": "Занять ещё место",
    "Click a free seat on the table": "Нажми на свободное место за столом", "Stand up": "Встать",
    "Dealer shows an Ace": "У крупье туз", "Pays 2 to 1 if the dealer has Blackjack": "Платит 2 к 1, если у крупье блэкджек",
    "Insurance?": "Страховка?", "No thanks": "Нет", "No answer = no insurance": "Нет ответа — без страховки", "Insurance": "Страховка",
    "Waiting for the other players…": "Ждём остальных игроков…", "Time's up = Stand": "Время вышло — Stand", "Waiting for ": "Ждём ",
    "Dealer plays…": "Крупье добирает…", "Repeat my bet": "Повторять ставку", "Next round soon": "Скоро новый раунд",
    "Turn your phone sideways": "Поверни телефон боком", "The blackjack table is made for holding the phone horizontally.": "Стол блэкджека сделан для телефона боком.",
    "Play upright anyway": "Всё равно играть вертикально",
    // казино: история раундов и проверка башмака, итоги в окне игрока, «Мои столы», хозяин
    "Round history": "История раундов", "You, all time:": "Ты, за всё время:", "hands · bet": "рук · ставки", "· result": "· итог",
    "You haven't played here yet.": "Ты ещё не играл здесь.", "Cancelled — bets returned": "Отменён — ставки вернулись",
    "Verify shoe": "Проверить башмак", "· can be checked when the shoe is finished": "· проверить можно, когда башмак кончится",
    "Download proof": "Скачать доказательство", "Your bets": "Твои ставки", "Dealing…": "Раздача…", "Bets placed": "Ставки сделаны", "Clear this circle": "Убрать фишки с этого круга", "Repeat": "Повтор", "Everything you can bet on this seat": "Всё, что можно поставить на это место", "Your seed: checked only in the browser that sent it": "Твой секрет: проверяется только в браузере, который его отправил", "No rounds yet.": "Раундов ещё не было.",
    "Locked before the seeds": "Запечатан до секретов", "Server seed fits the lock": "Секрет сервера подходит к замку",
    "Your seed is in the shoe": "Твой секрет в башмаке", "Seeds match their hashes": "Секреты сходятся с отпечатками",
    "A player's seed is in": "Есть секрет игрока", "The seeds give this shoe": "Из секретов выходит этот башмак",
    "Every card dealt matches": "Каждая сданная карта сходится", "No reshuffles": "Без перетасовок заново", "Proof format": "Формат доказательства",
    "✗ Something does not match": "✗ Что-то не сходится", "✓ Everything that can be checked matches": "✓ Всё, что можно проверить, сходится",
    "This browser can't check it (needs https). Download the proof and run verify_hand.py.": "Этот браузер не может проверить (нужен https). Скачай доказательство и запусти verify_hand.py.",
    "The shoe is still in play.": "Башмак ещё играет.", "Could not load the proof.": "Не удалось загрузить доказательство.",
    "🃏 Blackjack": "🃏 Блэкджек", "Casino result, all time": "Итог в казино за всё время", "show blackjack": "показывать блэкджек", "show casino games": "показывать игры казино", "Connection lost — reconnecting…": "Связь пропала — подключаемся…",
    "The table is stopped. Try again later.": "Стол остановлен. Попробуй позже.",
    "Something went wrong — the round was cancelled and bets returned.": "Что-то сломалось — раунд отменён, ставки вернулись.",
    // окно «Rebuy?» по центру стола турнира и плашка «ребай из лобби» (2026-12-01)
    "Leave · rebuy later from the lobby": "Уйти · ребай можно позже из лобби", "Rebuy is still open in the lobby": "Ребай ещё открыт в лобби",
    "Rebuy window at the table, seconds": "Окно ребая за столом, секунд",
    "Only when you have 0 chips. You get the starting stack again. After the window — from the lobby.":
      "Только когда фишек 0. Даётся стартовый стек заново. После окна — из лобби.",
    "Rebuy?": "Ребай?", "Rebuy and sit here again": "Сделать ребай и сесть сюда же", "Chips / BB": "Фишки / BB",
    "now: big blinds": "сейчас: большие блайнды", "now: chips": "сейчас: фишки",
    "All time": "Всё время", "30 days": "30 дней", "7 days": "7 дней",
    "All time ▾": "Всё время ▾", "30 days ▾": "30 дней ▾", "7 days ▾": "7 дней ▾", "Today ▾": "Сегодня ▾", "Change the period": "Сменить период",
    "Throw something": "Кинуть что-нибудь", "No color": "Без цвета", "Color": "Цвет",
    "A note can be at most 250 characters.": "Заметка — не больше 250 символов.", "Bad color.": "Неверный цвет.", "No such player.": "Нет такого игрока.",
    "Plays a hand: how often they put chips in before the flop (a free big blind doesn't count)": "Входит в игру: как часто кладёт фишки до флопа (бесплатный BB не считается)",
    "Raises first: how often they raise before the flop": "Рейзит первым: как часто рейзит до флопа",
    "Re-raises: how often they re-raise someone's raise before the flop": "Перерейзит: как часто отвечает рейзом на чужой рейз до флопа",
    "Gives up: how often they fold when someone re-raises them": "Сдаётся: как часто сбрасывает, когда его перерейзили",
    "Keeps betting: raised before the flop and bets again on the flop": "Продолжает: рейзил до флопа и снова ставит на флопе",
    "Folds to it: folds on the flop when the raiser bets again": "Сбрасывает: сбрасывает на флопе, когда рейзер ставит снова",
    "Steals blinds: raises from the last seats when everyone folded to them": "Крадёт блайнды: рейзит с последних мест, когда все до него сбросили",
    "Traps: checks, then raises when someone bets": "Ловушка: чекает, а потом рейзит на чужую ставку",
    "🖥 Your NoDiddyPoker app is out of date. Ask Sanya for the new version — tables then open in their own windows.":
      "🖥 Программа NoDiddyPoker устарела. Попроси у Саши новую версию — тогда столы будут открываться в своих окнах.", "Turn your phone upright": "Поверни телефон вертикально",
    "The table is made for holding the phone vertically.": "Стол сделан для телефона, который держат вертикально.", "Play sideways anyway": "Всё равно играть боком", "busting…": "вылетает…", "Password: at most 200 characters.": "Пароль: не больше 200 символов.",
    "Nickname: use letters from one alphabet (not a mix of Latin and Cyrillic).": "Ник: буквы одного алфавита (не смесь латиницы и кириллицы).",
    "That nickname is reserved. Pick another one.": "Этот ник занят для служебных целей. Выбери другой.",
    "Table closed": "Стол закрыт", "This table doesn't exist anymore — maybe the tournament moved you or it has ended.":
      "Этого стола больше нет — возможно, турнир пересадил тебя или закончился.",
    "Who's where": "Кто где", "All tables are full.": "Все столы заняты.", "Show": "Показать",
    "Playing now": "Идёт игра", "Full · playing": "Мест нет · идёт игра",
    "Empty — needs 2 players to start": "Пусто — нужно 2 игрока", "Empty — 1 vs 1": "Пусто — 1 на 1",
    "1 vs 1": "1 на 1", "You are seated at another table — leave it first.": "Ты сидишь за другим столом — сначала выйди из-за него.",
    "This table is full.": "За этим столом нет мест.",
    // MTT
    "Tournaments": "Турниры", "We're working on it": "Скоро будет", "Play cash game meanwhile": "А пока — кэш",
    // профиль
    "Your profile": "Твой профиль", "Close": "Закрыть", "Change photo": "Сменить фото", "📷 photo": "📷 фото",
    "OK": "OK", "Cancel": "Отмена", "New nickname": "Новый ник", "Current password": "Текущий пароль",
    "New password": "Новый пароль", "New password (6+ characters)": "Новый пароль (от 6 символов)", "Save password": "Сохранить пароль",
    "The photo must be under 4 MB.": "Фото должно быть меньше 4 МБ.", "Uploading photo…": "Загружаю фото…",
    "Photo updated — it shows at the table and on the leaderboard.": "Фото обновлено — его видно за столом и в рейтинге.",
    "Remove your profile photo?": "Убрать фото профиля?",
    "Password changed. Other devices need to log in again.": "Пароль изменён. На других устройствах нужно войти заново.",
    "Account created! Add a photo in the menu under your name.": "Аккаунт создан! Фото можно добавить в меню под твоим ником.",
    "Log out on this device?": "Выйти на этом устройстве?",
    // владелец
    "🛠 Owner tools": "🛠 Для владельца", "Only you see this": "Это видишь только ты",
    "— give it to friends so they can create an account": "— дай его друзьям, чтобы они создали аккаунт",
    "Save": "Сохранить", "Statistics": "Статистика",
    "Clears the all-time leaderboard for everyone. Accounts and photos stay.": "Обнуляет рейтинг у всех. Аккаунты и фото остаются.",
    "Reset statistics": "Обнулить статистику", "← Back to the lobby": "← Назад в лобби",
    "News text": "Текст новости", "For example: Friday 21:00 — Bomb Pot night, buy-in 20k": "Например: пятница 21:00 — вечер Bomb Pot, бай-ин 20k",
    "Pin to the top": "Закрепить сверху", "Post": "Опубликовать", "Pin": "Закрепить", "Unpin": "Открепить", "Delete": "Удалить",
    "Delete this news item?": "Удалить эту новость?", "Posted — everyone sees it on Home.": "Опубликовано — все видят на главной.",
    "Delete this message for everyone?": "Удалить это сообщение у всех?",
    "Reset password": "Сбросить пароль", "No accounts yet.": "Аккаунтов пока нет.", "Invite code saved.": "Код приглашения сохранён.",
    "Reset all-time statistics for EVERY player? Profiles and photos stay.": "Обнулить статистику ВСЕХ игроков? Профили и фото останутся.",
    "Statistics reset.": "Статистика обнулена.",
    // обновление сайта
    "⏳ Waiting for the first check of GitHub…": "⏳ Жду первую проверку GitHub…",
    "⚠ The server has changes that are not on GitHub — automatic updates are paused. Ask Claude to sort it out.":
      "⚠ На сервере есть изменения, которых нет на GitHub — обновления на паузе. Попроси Claude разобраться.",
    "🧪 New version on GitHub — running the tests…": "🧪 Новая версия на GitHub — идут тесты…",
    "✖ New version on GitHub failed the tests — it can't be installed": "✖ Новая версия на GitHub не прошла тесты — ставить нельзя",
    "Update site": "Обновить сайт", "Starting…": "Запускаю…", "Update started.": "Обновление запущено.",
    "Install the new version? The site restarts when nobody is sitting at a table (tables are cleared).":
      "Поставить новую версию? Сайт перезапустится, когда за столами никого не будет (столы очистятся).",
    // стол: шапка и кнопки
    "Chat": "Чат", "Results": "Итоги", "History": "История", "Invite": "Позвать",
    "Lobby: profile, photo, leaderboard": "Лобби: профиль, фото, рейтинг", "Who is up and who is down": "Кто в плюсе, кто в минусе",
    "Hand history: pick any hand and replay it": "История раздач: выбери любую и посмотри повтор", "Copy the link": "Скопировать ссылку",
    "Check / Fold": "Check / Fold", "Call any": "Call любую",            // «any» — не покерное слово
    // All-in or Fold (стол, где ходы — только All-in и Fold; покерные слова — по-английски)
    "All-in or Fold": "All-in или Fold", "VIP All-in or Fold": "VIP All-in или Fold", "Folded to you": "Все сбросили до тебя", "Nothing to pay": "Платить нечего",
    // лобби: страница AoF, ставки и VIP в Cash
    "All stakes": "Все ставки", "Regular": "Обычные", "Stack": "Стек", "How it works": "Как играть", "auto rebuy": "автодокупка",
    "NL Hold'em · 5 max · 10 s per move": "NL Hold'em · 5 мест · 10 с на ход",
    "No tables here — pick another game or stake.": "Здесь столов нет — выбери другую игру или ставку.",
    "No tables here at this stake — pick another.": "На этой ставке столов нет — выбери другую.",
    "No All-in or Fold tables yet.": "Столов All-in или Fold пока нет.",
    "players at All-in or Fold tables": "игроков за столами All-in или Fold",
    "F — fold · A — all-in": "F — Fold · A — All-in", "All-in or Fold: only All-in or Fold.": "All-in или Fold: только All-in или Fold.",
    "Bet amount": "Сумма ставки", "Max": "Макс", "Pot": "Банк", "All": "Всё",
    "Main": "Основной", "Side": "Побочный",            // плашки банков на столе (есть побочные)
    "Waiting for players…": "Ждём игроков…", "Hand history": "История раздач", "Chat message": "Сообщение в чат",
    "Tonight's results": "Итоги вечера",
    "Bought in — buy-in plus all rebuys. Now — chips at the table (or what they left with).":
      "Вложено — бай-ин плюс все докупки. Сейчас — фишки на столе (или с чем ушёл).",
    "Bought in": "Вложено", "Now": "Сейчас", "Result": "Итог", "Who pays whom": "Кто кому платит",
    "Start a new count": "Начать подсчёт заново", "Nobody has sat down yet.": "Пока никто не садился.",
    "Everyone is even — nobody owes anything.": "Все при своих — никто никому не должен.",
    "Start a new count? Everyone's current chips become their buy-in, and players who left disappear from the list.":
      "Начать подсчёт заново? Текущие фишки у всех станут бай-ином, а ушедшие пропадут из списка.",
    "Take a seat": "Сесть за стол", "Buy-in": "Бай-ин", "Sit down": "Сесть", "Just watch": "Просто смотреть",
    "You are out of chips": "Фишки закончились",
    "Rebuy to keep playing. Or close this and watch — you can rebuy any time with the button at the bottom left.":
      "Докупись, чтобы играть дальше. Или закрой и смотри — докупиться можно в любой момент кнопкой внизу слева.",
    "Rebuy amount": "Сумма докупки", "💰 Rebuy": "💰 Докупиться", "Watch": "Смотреть", "Close and watch": "Закрыть и смотреть",
    "Connection lost. Reconnecting…": "Связь пропала. Подключаюсь…",
    "Turn your phone": "Поверни телефон",
    "The table is made for landscape. The game keeps going — your seat and your timer too.":
      "Стол сделан для горизонтального экрана. Игра идёт дальше — и твоё место, и таймер.",
    "To start": "В начало", "Step back": "Шаг назад", "Step forward": "Шаг вперёд", "To end": "В конец",
    "▶ Play": "▶ Смотреть", "⏸ Pause": "⏸ Пауза", "Bad beat": "Bad beat",
    "☕ Sit out": "☕ Отойти", "Get dealt in again": "Снова получать карты", "Skip hands without leaving the table": "Пропускать раздачи, не вставая из-за стола",
    "🚪 Leave table": "🚪 Выйти из-за стола", "Leave the table? Your chips will be cashed out to the results.":
      "Выйти из-за стола? Твои фишки уйдут в итоги вечера.",
    "You can check for free. Fold anyway?": "Можно бесплатно сделать Check. Всё равно Fold?",
    "Link copied. Send your friends the poker login and password separately.": "Ссылка скопирована. Логин и пароль отправь друзьям отдельно.",
    "Copy the link and send it to your friends:": "Скопируй ссылку и отправь друзьям:",
    "Amounts in big blinds (BB)": "Суммы в больших блайндах (BB)", "Amounts in chips": "Суммы в фишках",
    "Right-click: show amounts in chips or BB": "Правый клик: суммы в фишках или в BB",
    "Everyone sees this card": "Эту карту видят все", "Click to show this card to everyone": "Нажми, чтобы показать карту всем",
    "Click to show this card when the hand ends": "Нажми, чтобы показать карту после раздачи",
    "Will be shown when the hand ends — click to cancel": "Покажется после раздачи — нажми, чтобы отменить",
    "Time bank used up": "Запас времени закончился", "Time bank is running": "Идёт запас времени", "Can no longer win": "Уже не может выиграть",
    "dealing without you…": "раздают без тебя…", "seconds to rebuy — the next hand waits for you": "секунд на докупку — следующая раздача ждёт тебя",
    "rebuying…": "докупается…", "equity": "шанс", "dead": "всё",
    "· blinds": "· блайнды", "· buy-in": "· бай-ин", "sitting out": "отошёл", "empty": "пусто", "Table": "Стол",
    "Preflop": "Префлоп", "Flop": "Флоп", "Turn": "Тёрн", "River": "Ривер",
    "🔔 Your turn — NoDiddyPoker": "🔔 Твой ход — NoDiddyPoker",
    "Everyone is all-in — cards up.": "Все в олл-ине — карты открыты.", "All-in — cards revealed": "Олл-ин — карты открыты",
    "Fold (left)": "Fold (ушёл)",
    "Click to throw something": "Нажми, чтобы кинуть", "Throw something": "Кинуть в игрока", "Nice hand": "Красиво!", "Nice hand!": "Красиво!", "Shit": "Говно",
    // честная перемешка
    "Fair": "Честность", "Fair shuffle": "Честная перемешка", "Fair shuffle: your phrase and the proof": "Честная перемешка: твоя фраза и проверка",
    "Before every hand the server locks the decks, then every player at the table adds a secret seed. The seeds together decide the shuffle, so no player can steer it, and a swapped deck shows up in the proof 3 times out of 4. After the hand you can check it.":
      "Перед каждой раздачей сервер запечатывает колоды, потом каждый игрок за столом добавляет свой секрет. Порядок карт выходит из всех секретов вместе, поэтому ни один игрок не может его подстроить, а подменённую сервером колоду проверка ловит в 3 случаях из 4. После раздачи это можно проверить.",
    "Your phrase": "Твоя фраза", "Anything you like": "Что угодно",
    "It never leaves this browser. Random bytes are added every hand, so you can keep the same phrase or leave it empty.":
      "Она не уходит из этого браузера. К ней каждую раздачу добавляются случайные байты, так что фразу можно не менять или оставить пустой.",
    "This browser can't make a seed here (it needs https), so the server makes one for you.":
      "Здесь этот браузер не может сделать секрет (нужен https), поэтому его делает за тебя сервер.",
    "Last hand": "Последняя раздача", "Fingerprint": "Отпечаток", "own seed": "свой секрет", "seed from the server": "секрет от сервера",
    "Good to know: the proof shows the shuffle was not steered. The server still deals the cards, so it does know them. A hand where every seed came from the server proves nothing.":
      "Важно: проверка показывает, что перемешку не подстроили. Карты всё равно раздаёт сервер, и он их знает. Раздача, где все секреты от сервера, ничего не доказывает.",
    "Verify the last hand": "Проверить последнюю раздачу", "🎲 Verify the shuffle": "🎲 Проверить перемешку", "⬇ Download proof": "⬇ Скачать доказательство",
    "Checking…": "Проверяю…", "Something does not match!": "Что-то не сходится!", "Everything that can be checked matches": "Всё, что можно проверить, сходится",
    "The math matches, but no player added a seed": "Расчёт сходится, но своего секрета не добавил никто",
    "This browser can't check here (it needs https). Download the proof instead.": "Здесь этот браузер не может проверить (нужен https). Скачай доказательство.",
    "The proof is damaged": "Доказательство повреждено",
    "The decks were locked before anyone's seed was known": "Колоды запечатали до того, как стал известен хоть один секрет",
    "The decks were changed after they were locked": "Колоды поменяли после того, как запечатали",
    "This browser did not see the decks being locked": "Этот браузер не видел, как запечатали колоды",
    "Your seed is in the shuffle": "Твой секрет участвует в перемешке", "Your seed is missing or was changed": "Твоего секрета нет или его подменили",
    "You had no seed in this hand": "Твоего секрета в этой раздаче не было",
    "All seeds match the hashes promised before": "Все секреты подходят к обещанным отпечаткам",
    "A seed does not match its promised hash": "Какой-то секрет не подходит к своему отпечатку",
    "Seeds from players": "Секретов от игроков:", "Every seed came from the server: this hand proves nothing": "Все секреты от сервера: эта раздача ничего не доказывает",
    "The seeds give exactly this shuffle": "Из секретов выходит именно эта перемешка", "The seeds give a different shuffle": "Из секретов выходит другая перемешка",
    "The 3 unused decks are real: 52 different cards": "3 лишние колоды настоящие: по 52 разные карты", "An unused deck is not a real deck": "Одна из лишних колод ненастоящая",
    "Every card you saw was in its place": "Каждая карта, которую ты видел, была на своём месте", "A card you saw was not in its place": "Какая-то карта, которую ты видел, была не на своём месте",
    "No reshuffles before this hand": "Перед раздачей не перемешивали заново", "Reshuffles before this hand": "Перемешиваний заново перед раздачей:",
    "Shuffle dropped: not enough players.": "Перемешка отменена: не хватает игроков.",
    "The server says your seed did not arrive, but this browser sent it.": "Сервер говорит, что твой секрет не дошёл, но этот браузер его отправил.",
    "Warning: the locked deck was changed. Your seed was not sent.": "Внимание: запечатанную колоду поменяли. Твой секрет не отправлен.",
    "Warning: the list of seeds was changed. Your seed was not sent.": "Внимание: список секретов поменяли. Твой секрет не отправлен.",
    // комбинации
    "High card": "Старшая карта", "Pair": "Пара", "Two pair": "Две пары", "Three of a kind": "Сет",
    "Straight": "Стрит", "Flush": "Флеш", "Full house": "Фулл-хаус", "Four of a kind": "Каре",
    "Straight flush": "Стрит-флеш", "Royal flush": "Роял-флеш",
    // ошибки с сервера
    "You can't throw that.": "Таким кинуть нельзя.", "There is nobody to throw at.": "Кидать не в кого.",
    "Slow down 🙂": "Помедленнее 🙂", "Too many messages — wait a minute 🙂": "Слишком много сообщений — подожди минутку 🙂",
    "Only the owner can delete messages.": "Удалять сообщения может только владелец.",
    "No such hand.": "Такой раздачи нет.", "That hand is no longer stored.": "Эта раздача уже не хранится.",
    "Only the table owner can reset the results.": "Обнулить итоги может только владелец.",
    "You are already at the table.": "Ты уже за столом.", "Pick a nickname in the lobby first.": "Сначала выбери ник в лобби.",
    "Take a seat first.": "Сначала сядь за стол.", "Unknown command.": "Неизвестная команда.",
    "Log in first.": "Сначала войди.", "You can change your nickname after you leave the table.": "Ник можно сменить, когда выйдешь из-за стола.",
    "Only the owner can do this.": "Это может только владелец.", "Write something first.": "Сначала напиши текст.",
    "No such news.": "Такой новости нет.", "Unknown action.": "Неизвестное действие.", "No such player.": "Такого игрока нет.",
    "This player is seated at a table — wait until they leave.": "Этот игрок сидит за столом — подожди, пока он выйдет.",
    "Only the owner can update the site.": "Обновлять сайт может только владелец.",
    "This version is not tested and ready yet.": "Эта версия ещё не проверена.",
    "That does not look like an image. Use JPG, PNG, WebP or GIF.": "Это не похоже на картинку. Подойдут JPG, PNG, WebP или GIF.",
    "Only the owner can reset the statistics.": "Обнулить статистику может только владелец.",
    "Invite code: 4–40 characters.": "Код приглашения: 4–40 символов.",
    "Wrong invite code. Ask the owner for it.": "Неверный код приглашения. Спроси у владельца.",
    "Nickname: 2–16 characters — letters, digits, space, dot, dash, underscore.":
      "Ник: 2–16 символов — буквы, цифры, пробел, точка, дефис, подчёркивание.",
    "That nickname is taken.": "Этот ник уже занят.", "Wrong nickname or password.": "Неверный ник или пароль.",
    "Your current password is wrong.": "Текущий пароль неверный.", "Password: at least 6 characters.": "Пароль: минимум 6 символов.",
    "Too many attempts. Wait 10 minutes and try again.": "Слишком много попыток. Подожди 10 минут и попробуй снова.",
    "It is not your turn.": "Сейчас не твой ход.", "You cannot check: call the bet or fold.": "Check нельзя: Call или Fold.",
    "Nothing to call — you can check.": "Уравнивать нечего — можно Check.", "Invalid amount.": "Неверная сумма.",
    "A raise must be bigger than the current bet.": "Raise должен быть больше текущей ставки.",
    "You cannot raise now: only call or fold.": "Сейчас Raise нельзя: только Call или Fold.",
    "You do not have that many chips.": "У тебя нет столько фишек.", "Enter the amount as a number.": "Введи сумму числом.",
    "That name is already at the table.": "Игрок с таким ником уже за столом.",
    "You are already at the table (in another tab?).": "Ты уже за столом (в другой вкладке?).",
    "You can only rebuy when you are out of chips.": "Докупиться можно, только когда фишки закончились.",
    "Wait until the hand is over.": "Подожди конца раздачи.", "You have no cards to show.": "Тебе нечего показывать.",
    "Which card?": "Какую карту?", "Something went wrong on the server.": "На сервере что-то пошло не так.",
    // карточка турнира в лобби (окно #mtt/<номер>)
    "Tournament": "Турнир", "Test tournament": "Пробный турнир",
    "Loading…": "Загружаю…", "Something went wrong.": "Что-то пошло не так.", "No such tournament.": "Такого турнира нет.",
    "Ended": "Закончен", "Starts in": "До старта", "Running for": "Идёт уже", "next level in": "следующий уровень через",
    "any moment": "вот-вот", "Registered": "Записались", "grows with each player": "растёт с каждым игроком",
    "Free": "Бесплатно", "no buy-in": "без бай-ина", "Starting stack": "Стартовый стек", "Late reg": "Поздн. рег.", "No": "Нет",
    "Players left": "Осталось игроков", "Avg. stack": "Средний стек", "Winner": "Победитель", "Your place": "Твоё место",
    "Levels played": "Сыграно уровней", "you can unregister until the start": "отписаться можно до старта",
    "free to play": "играем бесплатно", "Final places": "Места",
    "by chips · out at the bottom": "по фишкам · вылетевшие внизу",
    "No one yet. Be the first!": "Пока никого. Будь первым!", "Out": "Вылетели", "out": "вылетел", "Details": "Подробности",
    "No-Limit Hold'em": "No-Limit Hold'em", "Pot-Limit Omaha": "Pot-Limit Omaha", "· each rebuy costs the same": "· каждый ребай стоит столько же",
    "No rebuys": "Ребаев нет", "No late registration": "Без late registration",
    "👁 Watch": "👁 Смотреть", "when the owner presses Start": "когда владелец нажмёт Start", "· your local time": "· по твоим часам",
    "your time": "по твоим часам", "Played": "Сыгран",
    "Free tournament: no prize pool. The winner gets the trophy.": "Бесплатный турнир: призового фонда нет. Победителю — кубок.",
    "1st place": "1-е место", "2nd place": "2-е место", "3rd place": "3-е место",
    "Still growing: final when registration closes": "Ещё растёт: станет итоговым, когда закроется регистрация", "✓ Final prizes": "✓ Призы итоговые", "✓ Final: late reg and rebuys are closed": "✓ Итог: поздняя регистрация и ребаи закрыты", "Points": "Очки", "Prizes appear when players register.": "Призы появятся, когда игроки запишутся.", "next prize": "следующий приз", "(you)": "(ты)",
    "Play chips only: the site just keeps score between friends.": "Фишки ненастоящие: сайт просто ведёт счёт между друзьями.",
    "Blinds": "Блайнды", "Ante": "Анте", "Started": "Начался", "· final": "· последний",
    "Start times appear when the start time is set.": "Время уровней появится, когда будет назначен старт.",
    // панель турнира за столом (плашка слева вверху и подробная панель)
    "Position": "Место", "Hover or tap: prizes, next levels and more": "Наведи или нажми: призы, следующие уровни и другое",
    "Tournament card ›": "Карточка турнира ›", "Next level in": "Следующий уровень через", "Avg. stack": "Средний стек",
    "Your position by chips": "Твоё место по фишкам", "Late registration closes in": "Поздняя регистрация закроется через",
    "Open now": "Сейчас открыто",
    "No buy-in: play for the 🏆": "Без бай-ина: играем за 🏆",
    "Right-click any stack: show amounts in chips or BB": "Правый клик по любому стеку: суммы в фишках или в BB",
    // телефон вертикально: меню, шторки, строка-подсказка
    "Menu": "Меню", "Next prize": "След. приз", "is thinking": "думает",
    "Pick your move now — it plays on your turn": "Выбери ход заранее — он сработает в твой ход",
    "replay any hand": "повтор любой раздачи", "your phrase, proof": "твоя фраза, проверка",
    "who is up and down": "кто в плюсе, кто в минусе", "copy the link": "скопировать ссылку",
    "Sit out": "Отойти", "I'm back": "Я вернулся", "▶ I'm back": "▶ Я вернулся", "away": "нет на месте", "double board": "две доски", "deal me in": "снова раздавать мне", "cards fold for you": "карты сбрасываются за тебя",
    "Leave table": "Выйти из-за стола", "chips go to the results": "фишки уйдут в итоги",
    "prizes, levels": "призы, уровни", "Full screen": "Полный экран", "Exit full screen": "Выйти из полного экрана",
    "hide the browser bars": "без панелей браузера", "your seat stays": "место за тобой",
    "Full screen is not available here": "Полный экран здесь недоступен", "Less": "Меньше", "More": "Больше",
    "Tournament: prizes, levels and more": "Турнир: призы, уровни и другое",
    "Tournament deleted.": "Турнир удалён.",
    "Delete removes a tournament from all lists. Points and money already won stay on the leaderboard. A running tournament has to be cancelled first.":
      "Кнопка «Удалить» убирает турнир из всех списков. Очки и выигранные деньги остаются в рейтинге. Идущий турнир сначала нужно отменить (Cancel).",
    "Cancel the tournament first.": "Сначала отмени турнир (Cancel).", "No such tournament.": "Такого турнира нет.",
    // своё окно подтверждения (dialog.js)
    "Are you sure?": "Ты уверен?", "Leave": "Встать", "Reset": "Сбросить", "Install": "Установить", "Remove": "Убрать",
    "Copy text": "Скопировать", "Copied ✓": "Скопировано ✓", "Invite friends": "Позвать друзей",
    "Something went wrong": "Что-то пошло не так", "Start new count": "Начать новый подсчёт",
    // несколько столов (до 8): My tables в лобби, окна столов, «твой ход на другом столе»
    "My tables": "Мои столы", "Sit out all": "Отойти везде", "I'm back on all": "Вернуться везде",
    "Table limit reached — leave one to join another": "Больше столов нельзя — встань из-за одного, чтобы сесть за другой",
    "Your turn": "Твой ход", "Waiting": "Ждёт", "Sitting out": "Отошёл", "Signed up": "Записан", "starts soon": "скоро старт",
    "Open": "Открыть", "⧉ Pop out": "⧉ В окно", "Pop out": "В окно", "Your turn at": "Твой ход за столом",
    "Open this table in its own window (this tab goes back to the lobby)": "Открыть этот стол в отдельном окне (эта вкладка вернётся в лобби)",
    "Window is small — drag its edge to make it bigger": "Окно маленькое — потяни за край, чтобы увеличить",
    "Too many open tabs. Close some and reload this one.": "Слишком много открытых вкладок. Закрой лишние и обнови эту.",
    "You are already at this table.": "Ты уже за этим столом.",
    "Your tournament table is ready": "Стол турнира готов", "Hide": "Скрыть", "◉ In window": "◉ В окне",
  };

  // ---------- шаблоны: фразы с ником, суммой, числом ----------
  const A = "([+−-]?\\d[\\d,.]*(?:k)?(?: BB)?)";          // сумма: «1,500», «15 BB», «0.5 BB», «10k»
  const hand = (s) => s.split(" / ").map((x) => RU[x] || x).join(" / ");
  // баланс Đ (кошелёк): лобби — карточка, Collect, Richest
  Object.assign(RU, {
    "Balance": "Баланс", "Collect": "Забрать", "Collected": "Забрано", "Next in": "Ещё через", "balance": "баланс",
    "Leaderboard": "Рейтинг", "Diddy points": "Очки Diddy", "Richest": "Богачи",
    "Who has the most play chips on balance. Updates after every session.": "У кого больше всего фишек на балансе. Обновляется после каждой игры.",
    "The balance is off.": "Баланс выключен.",
    "· buy-in": "· бай-ин",
    // лобби 2026-11-29: меню профиля, страницы Cash, строка стола, окно «Take a seat» в лобби
    "Edit profile →": "Профиль →", "Elsewhere": "В других местах",
    "nobody": "никого", "Game": "Игра", "Sit": "Сесть", "No tables here yet.": "Здесь пока нет столов.",
    "Everyone sits with": "У всех одинаково", "Don't ask again for AoF": "Больше не спрашивать для AoF",
    "👁 Just watch the table": "👁 Просто посмотреть стол", "Pick a smaller table →": "Выбрать стол поменьше →",
    "No connection to the server. Try again in a moment.": "Нет связи с сервером. Попробуй через секунду.",
    "The server didn't answer. Try again.": "Сервер не ответил. Попробуй ещё раз.",
    // стол: окно «Сесть» и докупка с баланса, тост
    "From your balance": "С баланса", "Balance after": "Останется", "Your balance": "Твой баланс",
    "Not enough for this table — the smallest buy-in is": "Не хватает на этот стол — самый маленький бай-ин",
    "Free": "Бесплатные", "— collect it in the lobby": "— забери в лобби", "Pick a smaller table →": "Стол поменьше →",
    "Not enough balance": "Не хватает баланса", "Sit ·": "Сесть ·", "💰 Rebuy ·": "💰 Докупиться ·", "back to balance": "вернулось на баланс",
    "Couldn't take the buy-in from your balance. Try again.": "Не получилось списать бай-ин с баланса. Попробуй ещё раз.",
    "Couldn't take the rebuy from your balance. Try again.": "Не получилось списать докупку с баланса. Попробуй ещё раз.",
    // Auto offload и Rabbit hunt
    "Auto offload": "Автовывод", "Offload": "Автовывод", "→ balance": "→ на баланс",
    "on · extra → balance": "вкл · лишнее → баланс", "keep the buy-in, extra → balance": "держать бай-ин, лишнее → баланс",
    "Auto offload off.": "Автовывод выключен.",
    "Auto offload on: everything above your buy-in goes to the balance after each hand.": "Автовывод включён: после каждой раздачи всё, что выше бай-ина, уходит на баланс.",
    "Auto offload is on: after each hand everything above your buy-in goes to the balance. Click to turn off.": "Автовывод включён: после каждой раздачи всё, что выше бай-ина, уходит на баланс. Нажми, чтобы выключить.",
    "Auto offload is off. Click to keep your stack at the buy-in: after each hand everything above it goes to the balance.": "Автовывод выключен. Нажми, чтобы держать стек на уровне бай-ина: после каждой раздачи всё, что сверху, уходит на баланс.",
    "Auto offload: the stack stays at the buy-in, the rest goes to the balance after each hand": "Автовывод: стек держится на уровне бай-ина, остальное после каждой раздачи уходит на баланс",
    "Rabbit hunt": "Кролик", "hunted the rabbit": "открыл кролика", "Rabbit card — not in play": "Кроличья карта — не в игре",
    "Rabbit (": "Кролик (", "— not in play": "— не в игре", "Nothing to hunt in this hand.": "В этой раздаче кролика нет.",
    "Too late for the rabbit.": "Кролик уже убежал.",
    "ON": "ВКЛ", "Got it": "Понятно", "Turn off": "Выключить", "Auto offload is on": "Автовывод включён",
    "After each hand, everything above your buy-in goes to the balance.": "После каждой раздачи всё, что выше бай-ина, уходит на баланс.",
    "Remembered on all tables and devices until you turn it off.": "Запомнится на всех столах и устройствах, пока сам не выключишь.",
    "extra after each hand → balance": "лишнее после раздачи → баланс",
    // админка: баланс
    "💰 Balance": "💰 Баланс", "Journal": "Журнал", "+ Grant": "+ Выдать", "Set": "Поставить", "amount": "сумма",
    "Reset every balance to the start amount": "Сбросить баланс всем до стартовой суммы", "Reset balances": "Сбросить балансы",
    "When": "Когда", "Change": "Изменение", "Why": "Почему", "Where / who": "Где / кто", "Balances reset.": "Балансы сброшены.",
    "Enter the amount.": "Введи сумму.", "Deleted player": "Удалённый игрок", "· everyone · last 100": "· все · последние 100",
    "· off (wallet: false in the server config)": "· выключен (wallet: false в настройке сервера)",
    "start": "старт", "buy-in": "бай-ин", "rebuy": "докупка", "AoF top-up": "долив AoF", "left the table": "встал из-за стола", "auto offload": "автовывод",
    "back after restart": "вернулось после перезапуска", "owner: grant": "хозяин: выдал", "owner: set": "хозяин: поставил", "owner: reset": "хозяин: сброс",
  });
  const POT = { "Pot": "Банк", "Main pot": "Основной банк" };
  const potName = (s) => POT[s] || s.replace(/^Side pot (\d+)$/, "Побочный банк $1");
  const MONTHS = { January: "января", February: "февраля", March: "марта", April: "апреля", May: "мая", June: "июня",
    July: "июля", August: "августа", September: "сентября", October: "октября", November: "ноября", December: "декабря" };
  const MON = "(" + Object.keys(MONTHS).join("|") + ")";
  // русское число со словом: ruN(3, "ребай", "ребая", "ребаев") → «3 ребая»
  const ruN = (n, one, few, many) => {
    const k = Math.abs(Number(String(n).replace(/,/g, ""))) % 100, d = k % 10;
    return `${n} ${k > 10 && k < 20 ? many : d === 1 ? one : d >= 2 && d <= 4 ? few : many}`;
  };
  const PATTERNS = [
    // казино
    [/^bets ([\d,.k]+) – ([\d,.k]+)$/, (m) => `ставки ${m[1]} – ${m[2]}`],
    [/^bets from ([\d,.kM]+)$/, (m) => `ставки от ${m[1]}`],
    [/^from ([\d,.kM]+)$/, (m) => `от ${m[1]}`],
    [/^(\d+) seats · bets from (.+)$/, (m) => `мест: ${m[1]} · ставки от ${m[2]}`],
    [/^The bet starts at ([\d,]+)\.$/, (m) => `Ставка — от ${m[1]}.`],
    [/^seat (\d+)$/, (m) => `место ${m[1]}`],
    [/^Seat (\d+)$/, (m) => `Место ${m[1]}`],
    [/^· Dealer (.+)$/, (m) => `· Крупье ${m[1]}`],
    [/^Shoe (\d*)$/, (m) => `Башмак ${m[1]}`],
    [/^([\d,]+) hands · bet Đ ([\d,]+)$/, (m) => `${m[1]} рук · ставки Đ ${m[2]}`],
    [/^([\d,]+) runs · bet Đ ([\d,]+)$/, (m) => `${ruN(m[1], "забег", "забега", "забегов")} · ставки Đ ${m[2]}`],     // Diddy Rush
    [/^(\d+) seats · bets (.+)$/, (m) => `мест: ${m[1]} · ставки ${m[2]}`],
    [/^You · (\d+)$/, (m) => `Ты · ${m[1]}`],
    [/^Your (bet|turn) · seat (\d+)(?: · hand (\d+))?$/, (m) => `${m[1] === "bet" ? "Твоя ставка" : "Твой ход"} · место ${m[2]}${m[3] ? ` · рука ${m[3]}` : ""}`],
    [/^Your turn · seat (\d+) · hand (\d+)$/, (m) => `Твой ход · место ${m[1]} · рука ${m[2]}`],
    [/^Insurance\? · seat (\d+)$/, (m) => `Страховка? · место ${m[1]}`],
    [/^Your seat (\d+)$/, (m) => `Твоё место ${m[1]}`],
    [/^Round (\d+)( · result)?$/, (m) => `Раунд ${m[1]}${m[2] ? " · итог" : ""}`],
    [/^● Round (\d+)$/, (m) => `● Раунд ${m[1]}`],
    [/^Repeat ([\d,]+)$/, (m) => `Повтор ${m[1]}`],
    [/^(\d+) hands$/, (m) => `рук: ${m[1]}`],
    [/^Dealer shows (\d+|\?|A)$/, (m) => `У крупье ${m[1] === "A" ? "туз" : m[1]}`],
    [/^Stand · (\d+)$/, (m) => `Stand · ${m[1]}`],
    [/^(\d+)s$/, (m) => `${m[1]} с`],
    [/^You can take at most (\d+) seats\.$/, (m) => `Можно занять не больше ${m[1]} мест.`],
    [/^Bet ([\d,]+) … ([\d,]+)\.$/, (m) => `Ставка ${m[1]} … ${m[2]}.`],
    [/^The bet must be a multiple of ([\d,]+)\.$/, (m) => `Ставка должна быть кратна ${m[1]}.`],
    [/^You're out · (\d+)(?:st|nd|rd|th)$/, (m) => `Ты вылетел · ${m[1]}-й`],
    [/^· ([\d,]+) chips$/, (m) => `· ${m[1]} фишек`],
    [/^Rebuy ([€$][\d.,]+)$/, (m) => `Ребай ${m[1]}`],
    [/^Rebuy ([€$][\d.,]+) in lobby$/, (m) => `Ребай ${m[1]} в лобби`],
    [/^You can play at most (\d+) tables at once\. Leave one first\.$/, (m) => `Можно играть максимум за ${m[1]} столами сразу. Сначала встань из-за одного.`],
    [/^stack back to ([\d,]+)$/, (m) => `стек снова ${m[1]}`],
    [/^Auto offload on · keeps ([\d,]+)$/, (m) => `Автовывод включён · держит ${m[1]}`],
    // лобби 2026-11-29
    [/^(#\d+|—) leaderboard$/, (m) => `${m[1]} в рейтинге`],
    [/^([\d,]+) hands$/, (m) => ruN(m[1], "раздача", "раздачи", "раздач")],
    [/^(.+) tables$/, (m) => (/^(Hold'em|Omaha|Bomb Pot|VIP)$/.test(m[1]) ? `Столы ${m[1]}` : null)],
    [/^At (.+) tables$/, (m) => `За столами ${m[1]}`],
    [/^empty · (\d+) seats$/, (m) => `пусто · мест ${m[1]}`],
    [/^(\S+) BB · auto rebuy$/, (m) => `${m[1]} BB · автодокупка`],
    [/^Players (\d+)$/, (m) => `Игроки ${m[1]}`],
    [/^(\d+) online$/, (m) => `${m[1]} онлайн`],
    [/^Running · level (\d+)$/, (m) => `Идёт · уровень ${m[1]}`],
    // несколько турниров сразу (лобби, My tables, карточка, пульт)
    [/^Back to table (\d+)$/, (m) => `К столу ${m[1]}`],
    [/^(.+) is out and can still rebuy$/, (m) => `${m[1]} вылетел, но ещё может сделать ребай`],
    [/^✓ (All time|30 days|7 days|Today)$/, (m) => `✓ ${T(m[1])}`],        // меню периода в окне статистики
    [/^· table (\d+) · (\d+)(?:st|nd|rd|th) of (\d+)$/, (m) => `· стол ${m[1]} · ${m[2]}-й из ${m[3]}`],
    [/^Now · (\d+)$/, (m) => `Сейчас · ${m[1]}`],
    [/^(\w+) · level (\d+) · ([\d,]+\/[\d,]+)(?: · (\d+)(?:st|nd|rd|th) of (\d+))?$/, (m) => `${m[1]} · уровень ${m[2]} · ${m[3]}` + (m[4] ? ` · ${m[4]}-й из ${m[5]}` : "")],
    [/^starts (today|tomorrow|in (\d+) days)( \d\d:\d\d)?$/, (m) => `начало ${m[1] === "today" ? "сегодня" : m[1] === "tomorrow" ? "завтра" : `через ${m[2]} дн.`}${m[3] || ""}`],
    [/^Open: (\d+) of (\d+)$/, (m) => `Открыто: ${m[1]} из ${m[2]}`],
    [/^(\d+) of (\d+) open$/, (m) => `открыто ${m[1]} из ${m[2]}`],
    [/^(\d+) tournaments are already open — finish or cancel one first\.$/, (m) => `Уже открыто турниров: ${m[1]}. Сначала закончи или отмени один.`],
    [/^Level (\d+) · (\d+)\/(\d+) left$/, (m) => `Уровень ${m[1]} · осталось ${m[2]}/${m[3]}`],
    [/^([\d,]+\/[\d,]+) · (\d+) of (\d+) left(?: · you are (\d+)(?:st|nd|rd|th))?$/, (m) => `${m[1]} · осталось ${m[2]} из ${m[3]}` + (m[4] ? ` · ты ${m[4]}-й` : "")],
    [/^lvl (\d+) · (\d+) left$/, (m) => `ур. ${m[1]} · осталось ${m[2]}`],
    [/^(\d+)(?:st|nd|rd|th)$/, (m) => `${m[1]}-е`],
    [/^level (\d+) · ([\d,]+\/[\d,]+) · (\d+) of (\d+) left$/, (m) => `уровень ${m[1]} · ${m[2]} · осталось ${m[3]} из ${m[4]}`],
    [/^(today|tomorrow|in (\d+) days|start by the owner)( \d\d:\d\d)? · (\d+) registered$/, (m) =>
      `${m[1] === "today" ? "сегодня" : m[1] === "tomorrow" ? "завтра" : m[2] ? `через ${m[2]} дн.` : "старт по кнопке владельца"}${m[3] || ""} · записано: ${m[4]}`],
    [/^🏆 (.+) · (\d+) players$/, (m) => `🏆 ${m[1]} · игроков: ${m[2]}`],
    // карточка турнира в лобби
    [/^of (\d+)$/, (m) => `из ${m[1]}`],
    [/^Your turn at (.+) — open it$/, (m) => `Твой ход за столом ${m[1]} — открыть`],
    [/^Delete tournament (.+)\? This can't be undone\.$/, (m) => `Удалить турнир ${m[1]}? Отменить нельзя.`],
    [/^time bank (\d+)s$/, (m) => `запас времени ${m[1]} с`],
    [/^next hand in (\d+) s$/, (m) => `следующая раздача через ${m[1]} с`],
    [/^(\d+) of (\d+)$/, (m) => `${m[1]} из ${m[2]}`],
    [/^You are (\d+)(?:st|nd|rd|th) by chips of (\d+) players left$/, (m) => `Ты ${m[1]}-й по фишкам из ${m[2]} оставшихся`],
    [/^(\d+) tables?$/, (m) => ruN(m[1], "стол", "стола", "столов")],
    [/^([\d,]+) BB at level 1$/, (m) => `${m[1]} BB на 1-м уровне`],
    [/^to lvl (\d+)$/, (m) => `до ур. ${m[1]}`],
    [/^until about (\d\d:\d\d)$/, (m) => `примерно до ${m[1]}`],
    [/^\(about (\d\d:\d\d)\)$/, (m) => `(примерно до ${m[1]})`],
    [/^until the end of level (\d+)$/, (m) => `до конца уровня ${m[1]}`],
    [/^open until the end of level (\d+)$/, (m) => `открыты до конца уровня ${m[1]}`],
    [/^were open until the end of level (\d+)$/, (m) => `были открыты до конца уровня ${m[1]}`],
    [/^closed after level (\d+)$/, (m) => `закрыты после уровня ${m[1]}`],
    [/^Blinds · lvl (\d+)$/, (m) => `Блайнды · ур. ${m[1]}`],
    [/^next ([\d,]+ \/ [\d,]+)( · ante ([\d,]+))?$/, (m) => `дальше ${m[1]}${m[2] ? " · анте " + m[3] : ""}`],
    [/^ante ([\d,]+)$/, (m) => `анте ${m[1]}`],
    [/^next prize ([$€][\d,.]+) \((\d+)(st|nd|rd|th)\)$/, (m) => `следующий приз ${m[1]} (${m[2]}-е место)`],
    [/^won ([$€][\d,.]+)$/, (m) => `выигрыш ${m[1]}`],
    [/^\+ (\d+) rebuys?$/, (m) => `+ ${ruN(m[1], "ребай", "ребая", "ребаев")}`],
    [/^(\d+) places? paid$/, (m) => `${ruN(m[1], "призовое место", "призовых места", "призовых мест")}`],
    [/^won ([$€][\d,.]+) · paid ([$€][\d,.]+)$/, (m) => `выигрыш ${m[1]} · заплачено ${m[2]}`],
    [/^no prize · paid ([$€][\d,.]+)$/, (m) => `без приза · заплачено ${m[1]}`],
    [/^buy-in ([$€][\d,.]+)$/, (m) => `бай-ин ${m[1]}`],
    [/^Table (\d+)$/, (m) => `Стол ${m[1]}`],
    [/^Table (\d+) · hands keep going without you$/, (m) => `Стол ${m[1]} · раздачи идут и без тебя`],
    [/^Table (\d+) · (\d+) players?$/, (m) => `Стол ${m[1]} · ${ruN(m[2], "игрок", "игрока", "игроков")}`],
    [/^Watch Table (\d+)$/, (m) => `Смотреть стол ${m[1]}`],
    [/^A–Z · (\d+) of (\d+)$/, (m) => `А–Я · ${m[1]} из ${m[2]}`],
    [/^out · level (\d+)$/, (m) => `вылет · ур. ${m[1]}`],
    [/^started (\d\d:\d\d) · level (\d+) of (\d+)$/, (m) => `старт ${m[1]} · уровень ${m[2]} из ${m[3]}`],
    [/^(\d\d:\d\d) – (\d\d:\d\d) · lasted (?:(\d+) h )?(\d+) m$/, (m) => `${m[1]} – ${m[2]} · шёл ${m[3] ? m[3] + " ч " : ""}${m[4]} мин`],
    [/^· (\d+) entr(?:y|ies) \+ (\d+) rebuys?$/, (m) => `· ${ruN(m[1], "вход", "входа", "входов")} + ${ruN(m[2], "ребай", "ребая", "ребаев")}`],
    [/^· for players who are out · ([\d,]+) chips each$/, (m) => `· для вылетевших · по ${m[1]} фишек`],
    [/^· (\d+) made$/, (m) => `· сделано: ${m[1]}`],
    [/^(\d+) seats per table · (\d+) tables? now$/, (m) => `${m[1]} мест за столом · сейчас ${ruN(m[2], "стол", "стола", "столов")}`],
    [/^\(a new one opens at (\d+) players\)$/, (m) => `(новый откроется при ${m[1]} игроках)`],
    [/^(\d+) seats per table$/, (m) => `${m[1]} мест за столом`],
    [/^today (\d\d:\d\d)$/, (m) => `сегодня ${m[1]}`],
    [/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec), (\d\d:\d\d) – (\d\d:\d\d)$/,
      (m) => `${T(`${m[1]} ${m[2]} ${m[3]}, ${m[4]}`)} – ${m[5]}`],
    [/^(\d+) × ([$€][\d,.]+) so far$/, (m) => `${m[1]} × ${m[2]} пока`],
    [/^(\d+) entries × ([$€][\d,.]+) \((\d+) players \+ (\d+) rebuys?\)$/, (m) => `${ruN(m[1], "вход", "входа", "входов")} × ${m[2]} (${ruN(m[3], "игрок", "игрока", "игроков")} + ${ruN(m[4], "ребай", "ребая", "ребаев")})`],
    [/^Still growing: (late reg and rebuys|late reg|rebuys) open until the end of level (\d+)$/, (m) => `Ещё растёт: ${{"late reg and rebuys": "поздняя регистрация и ребаи открыты", "late reg": "поздняя регистрация открыта", "rebuys": "ребаи открыты"}[m[1]]} до конца уровня ${m[2]}`],
    [/^More players — more paid places: from (\d+) entries (\d+) places are paid\.$/, (m) => `Больше игроков — больше призовых мест: от ${m[1]} входов платят ${m[2]} мест(а).`],
    [/^(\d+)(?:st|nd|rd|th)–(\d+)(?:st|nd|rd|th) get nothing\. Shared places split their prizes\.$/, (m) => `${m[1]}–${m[2]} места без приза. Если место делят, делят и призы.`],
    [/^(\d+) (min|sec) each( · no ante| · ante from level (\d+))?$/, (m) => `по ${m[1]} ${m[2] === "min" ? "мин" : "с"}` + (m[3] ? (m[4] ? ` · анте с уровня ${m[4]}` : " · без анте") : "")],
    [/^· (\d\d:\d\d) left$/, (m) => `· осталось ${m[1]}`],
    [/^Level (\d+) was not played\.$/, (m) => `Уровень ${m[1]} не сыгран.`],
    [/^Levels (\d+)–(\d+) were not played\.$/, (m) => `Уровни ${m[1]}–${m[2]} не сыграны.`],
    // даты: «Today, 13:53», «25 November, 13:53», «25 November 2026», «25 November at 13:54»
    [/^(Today|Yesterday), (\d\d:\d\d)$/, (m) => `${RU[m[1]]}, ${m[2]}`],
    [new RegExp(`^(\\d{1,2}) ${MON}(?: (\\d{4}))?(?:,| at) (\\d\\d:\\d\\d)$`), (m) => `${m[1]} ${MONTHS[m[2]]}${m[3] ? " " + m[3] : ""}, ${m[4]}`],
    [new RegExp(`^(\\d{1,2}) ${MON}(?: (\\d{4}))?$`), (m) => `${m[1]} ${MONTHS[m[2]]}${m[3] ? " " + m[3] : ""}`],
    [/^(.+) \(you\)$/, (m) => `${m[1]} (ты)`],
    [/^(.+) joined NoDiddyPoker$/, (m) => `${m[1]} теперь с нами в NoDiddyPoker`],
    [/^(.+) is the new #1 on the Diddy leaderboard \((.+) Diddy points\)$/, (m) => `${m[1]} — новый №1 в рейтинге Дидди (${m[2]} Дидди-очков)`],
    [/^(.+) is the new #1 on the Diddy leaderboard \((.+)\)$/, (m) => `${m[1]} — новый №1 в рейтинге Дидди (${m[2]})`],
    [/^(.+) is the new #1 on the leaderboard \((.+)\)$/, (m) => `${m[1]} — новый №1 в рейтинге (${m[2]})`],
    [/^(\d+) live$/, (m) => `${m[1]} идёт`],
    // короткие даты: «Fri 4 Dec, 21:00» (+ хвост « · 4 per table»)
    [/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(, \d\d:\d\d)?( · .+)?$/, (m) => {
      const wd = { Mon: "пн", Tue: "вт", Wed: "ср", Thu: "чт", Fri: "пт", Sat: "сб", Sun: "вс" }[m[1]];
      const mo = { Jan: "янв", Feb: "фев", Mar: "мар", Apr: "апр", May: "мая", Jun: "июн", Jul: "июл", Aug: "авг", Sep: "сен", Oct: "окт", Nov: "ноя", Dec: "дек" }[m[3]];
      const tail = m[5] ? " · " + m[5].slice(3).split(" · ").map((x) => T(x).replace(/^(\d) per table$/, "$1 за столом").replace(/^test$/, "пробный")).join(" · ") : "";
      return `${wd} ${m[2]} ${mo}${m[4] || ""}${tail}`;
    }],
    // журнал турнира (тексты сервера)
    [/^(.+) started: (\d+) players, (\d+) tables?$/, (m) => `${m[1]}: старт, игроков ${m[2]}, столов ${m[3]}`],
    [/^Level (\d+): blinds (.+?)(, ante (.+))?$/, (m) => `Уровень ${m[1]}: блайнды ${m[2]}${m[3] ? ", анте " + m[4] : ""}`],
    // лог пульта: «👤 ник · что нажал»
    [/^👤 (.+?) · (renamed .+|currency .+)$/, (m) => `👤 ${m[1]} · ` + m[2].split(" · currency ").map((x, i) => (i || x.startsWith("currency ")
      ? "валюта " + x.replace(/^currency /, "") : x.replace(/^renamed (.+) → (.+)$/, "переименовал $1 → $2"))).join(" · ")],
    [/^👤 (.+) · (.+)$/, (m) => `👤 ${m[1]} · ${({ "start": "старт", "pause": "пауза", "next level": "следующий уровень", "resume": "продолжить",
      "cancel": "отмена", "removed bots": "убрал ботов", "start time": "время старта", "open registration": "открыл регистрацию",
      "removed a player": "убрал игрока" })[m[2]] || m[2].replace(/^removed (.+)$/, "убрал $1").replace(/^late reg until level (\d+)$/, "поздняя регистрация до уровня $1").replace(/^added (\d+) bots$/, "добавил ботов: $1")}`],
    [/^(.+) is out — (\d+)(st|nd|rd|th) place$/, (m) => `${m[1]} вылетел — ${m[2]}-е место`],
    [/^(.+) is out — \? place$/, (m) => `${m[1]} вылетел`],
    [/^(.+) rebuys$/, (m) => `${m[1]} делает rebuy`],
    [/^Table (\d+) closed, players moved$/, (m) => `Стол ${m[1]} закрыт, игроки пересажены`],
    [/^(.+) wins (.+)!$/, (m) => `${m[1]} выигрывает ${m[2]}!`],
    [/^(.+) chips · (\d+)-(min|sec) levels$/, (m) => `${m[1]} фишек · уровни по ${m[2]} ${m[3] === "min" ? "мин" : "с"}`],
    [/^([$€][\d,.]+) buy-in$/, (m) => `бай-ин ${m[1]}`],
    [/^([$€][\d,.]+) buy-in · (.+)$/, (m) => `бай-ин ${m[1]} · ${T(m[2])}`],
    // PKO: баунти
    [/^([$€][\d,.]+) buy-in PKO · (.+)$/, (m) => `бай-ин ${m[1]} PKO · ${T(m[2])}`],
    [/^\+ bounty ([$€][\d,.]+) on every player$/, (m) => `+ баунти ${m[1]} на каждом игроке`],
    [/^([$€][\d,.]+) on every player$/, (m) => `${m[1]} на каждом игроке`],
    [/^([$€][\d,.]+) bounty on every player$/, (m) => `баунти ${m[1]} на каждом игроке`],
    [/^in bounties · ([$€][\d,.]+) each$/, (m) => `в баунти · по ${m[1]}`],
    [/^(.*)bounties ([$€][\d,.]+)$/, (m) => `${m[1]}баунти ${m[2]}`],
    [/^(🎯 [$€][\d,.]+ · )?won ([$€][\d,.]+) in bounties$/, (m) => `${m[1] || ""}выиграл ${m[2]} в баунти`],
    [/^PKO: ([$€][\d,.]+) for places \+ ([$€][\d,.]+) in bounties \(([$€][\d,.]+) on every entry\)\.$/,
      (m) => `PKO: ${m[1]} за места + ${m[2]} в баунти (по ${m[3]} на каждом входе).`],
    [/^([$€][\d,.]+) \+ bounty$/, (m) => `${m[1]} + баунти`],
    [/^next prize ([$€][\d,.]+) \+ bounty \((\d+)(st|nd|rd|th)\)$/, (m) => `следующий приз ${m[1]} + баунти (${m[2]}-е)`],
    [/^(\d+)% of the places pool$/, (m) => `${m[1]}% фонда за места`],
    [/^PKO: \+ ([$€][\d,.]+) in bounties, paid for knockouts$/, (m) => `PKO: + ${m[1]} в баунти, их платят за выбитых`],
    [/^incl\. ([$€][\d,.]+) in bounties$/, (m) => `в том числе ${m[1]} баунти`],
    [/^(.+) knocks out (.+) and wins a bounty of ([$€][\d,.]+)$/, (m) => `${m[1]} выбивает ${m[2]} и забирает баунти ${m[3]}`],
    [/^(.+) knocks out (.+): ([$€][\d,.]+) now, bounty ([$€][\d,.]+)$/, (m) => `${m[1]} выбивает ${m[2]}: ${m[3]} сразу, баунти теперь ${m[4]}`],
    [/^Bounty: knock (.+) out to win half of it, the other half is added to your own bounty$/,
      (m) => `Баунти: выбей ${m[1]} — половина твоя, другая половина прибавится к твоему баунти`],
    [/^prize pool ([$€][\d,.]+)( · next prize ([$€][\d,.]+) \((\d+)(st|nd|rd|th)\))?$/, (m) => `призовой фонд ${m[1]}` + (m[2] ? ` · следующий приз ${m[3]} (${m[4]}-е)` : "")],
    [/^prize pool ([$€][\d,.]+) · buy-in ([$€][\d,.]+)$/, (m) => `призовой фонд · бай-ин ${m[2]}`],
    [/^([$€][\d,.]+) with (\d+) players$/, (m) => `${m[1]} при ${m[2]} игроках`],
    [/^With (\d+) players: prize pool ([$€][\d,.]+) →$/, (m) => `При ${m[1]} игроках: фонд ${m[2]} →`],
    [/^(\d+)(st|nd|rd|th) ([$€][\d,.]+)$/, (m) => `${m[1]}-е ${m[3]}`],
    [/^([$€][\d,.]+) ?\((\d+)(st|nd|rd|th)\)$/, (m) => `${m[1]} (${m[2]}-е)`],
    [/^you · won ([$€][\d,.]+)$/, (m) => `ты · выиграл ${m[1]}`],
    [/^· (\d+) players · prize pool ([$€][\d,.]+)( · test)?$/, (m) => `· игроков: ${m[1]} · фонд ${m[2]}${m[3] ? " · пробный" : ""}`],
    [/^(\d+) of (\d+) left$/, (m) => `осталось ${m[1]} из ${m[2]}`],
    [/^(\d+) left$/, (m) => `осталось ${m[1]}`],
    [/^avg (.+)$/, (m) => `средний ${m[1]}`],
    [/^Level (\d+)$/, (m) => `Уровень ${m[1]}`],
    [/^next: (.+) in$/, (m) => `дальше: ${m[1]} через`],
    [/^You · table (\d+)$/, (m) => `Ты · стол ${m[1]}`],
    [/^(\d+) BB · place (\d+) of (\d+) · avg (.+)$/, (m) => `${m[1]} BB · место ${m[2]} из ${m[3]} · средний ${m[4]}`],
    [/^(\d+)(st|nd|rd|th) place$/, (m) => `${m[1]}-е место`],
    [/^(\d+)(st|nd|rd|th)( 🏆)?$/, (m) => `${m[1]}-е${m[3] || ""}`],
    [/^You finished (\d+)(st|nd|rd|th)$/, (m) => `Ты на ${m[1]}-м месте`],
    [/^in (\d+) days$/, (m) => `через ${m[1]} дн.`],
    [/^running · level (\d+) · (\d+) left$/, (m) => `идёт · уровень ${m[1]} · осталось ${m[2]}`],
    [/^(.+) chips$/, (m) => `${m[1]} фишек`],
    [/^(\d+)-(min|sec) levels$/, (m) => `уровни по ${m[1]} ${m[2] === "min" ? "мин" : "с"}`],
    [/^ante from lvl (\d+)$/, (m) => `анте с ур. ${m[1]}`],
    [/^late reg to lvl (\d+)$/, (m) => `поздняя рег. до ур. ${m[1]}`],
    [/^rebuys to lvl (\d+)$/, (m) => `ребаи до ур. ${m[1]}`],
    [/^(\d) per table$/, (m) => `${m[1]} за столом`],
    [/^(\d+) of (\d+)$/, (m) => `${m[1]} из ${m[2]}`],
    [/^· (\d+) players( · test)?$/, (m) => `· игроков: ${m[1]}${m[2] ? " · пробный" : ""}`],
    [/^· (\d+) pts$/, (m) => `· ${m[1]} очков`],
    [/^you · \+(\d+) pts$/, (m) => `ты · +${m[1]} очков`],
    [/^(MON|TUE|WED|THU|FRI|SAT|SUN)$/, (m) => ({ MON: "ПН", TUE: "ВТ", WED: "СР", THU: "ЧТ", FRI: "ПТ", SAT: "СБ", SUN: "ВС" })[m[1]]],
    [/^(\d{1,2}) (JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)$/, (m) => `${m[1]} ${({ JAN: "ЯНВ", FEB: "ФЕВ", MAR: "МАР", APR: "АПР", MAY: "МАЯ", JUN: "ИЮН", JUL: "ИЮЛ", AUG: "АВГ", SEP: "СЕН", OCT: "ОКТ", NOV: "НОЯ", DEC: "ДЕК" })[m[2]]}`],
    [/^Level (\d+) of (\d+)$/, (m) => `Уровень ${m[1]} из ${m[2]}`],
    [/^Next: (.+)$/, (m) => `Дальше: ${m[1]}`],
    [/^(\d+) \/ (\d+) left$/, (m) => `осталось ${m[1]} из ${m[2]}`],
    [/^(\d+) registered$/, (m) => `записано: ${m[1]}`],
    [/^registered \(max (\d+)\)$/, (m) => `записано (максимум ${m[1]})`],
    [/^by stack · (\d+) of (\d+) left$/, (m) => `по стеку · осталось ${m[1]} из ${m[2]}`],
    [/^average stack · (\d+) BB$/, (m) => `средний стек · ${m[1]} BB`],
    [/^(\d+)(st|nd|rd|th) · out at level (.+)$/, (m) => `${m[1]}-е место · вылет на уровне ${m[3]}`],
    [/^started (\d\d:\d\d) · (\d) per table$/, (m) => `начался в ${m[1]} · ${m[2]} за столом`],
    [/^(.+) · (\d) per table( · test)?$/, (m) => `${T(m[1])} · ${m[2]} за столом${m[3] ? " · пробный" : ""}`],
    [/^\((\d+) rebuys?\)$/, (m) => `(ребаев: ${m[1]})`],
    [/^Extend to level (\d+)$/, (m) => `Продлить до уровня ${m[1]}`],
    [/^Reopen until level (\d+)$/, (m) => `Открыть снова до уровня ${m[1]}`],
    [/^🕑 Late registration open until the end of level (\d+)\.$/, (m) => `🕑 Поздняя регистрация открыта до конца уровня ${m[1]}.`],
    [/^🕑 Late registration closed after level (\d+)\.$/, (m) => `🕑 Поздняя регистрация закрыта после уровня ${m[1]}.`],
    [/^Restored after a restart — continues by itself in (\d+) min, or press Resume\.$/, (m) => `Восстановлен после перезапуска — продолжится сам через ${m[1]} мин, или нажми «Продолжить».`],
    [/^Remove (.+)\? Their chips leave the game and they finish in the next place out\.$/, (m) => `Убрать ${m[1]}? Его фишки уйдут из игры, а место будет как у следующего вылетевшего.`],
    [/^(.+) removed\.$/, (m) => `${m[1]} убран.`],
    [/^Watch table (\d+)$/, (m) => `Смотреть стол ${m[1]}`],
    [/^Remove (.+)$/, (m) => `Убрать ${m[1]}`],
    [/^(\d+) players are still in\. Hands stop, nobody gets (points|prizes) or the trophy\. Can't be undone\.$/, (m) => `В игре ещё ${m[1]}. Раздачи остановятся, призов и кубка никто не получит. Отменить нельзя.`],
    [/^(\d+) players are registered\. Registration closes and nobody plays\. Can't be undone\.$/, (m) => `Записано: ${m[1]}. Регистрация закроется, никто не сыграет. Отменить нельзя.`],
    [/^~(.+)$/, (m) => "~" + m[1].replace(/ h /, " ч ").replace(/ m$/, " м").replace(/ min$/, " мин")],
    [/^usually (.+) – (.+) with (\d+) players$/, (m) => `обычно ${m[1]} – ${m[2]} при ${m[3]} игроках`],
    [/^≈ (.+) after start$/, (m) => `≈ ${m[1].replace(/ h /, " ч ").replace(/ m$/, " м").replace(/ min$/, " мин")} после старта`],
    [/^= (.+) BB at level 1$/, (m) => `= ${m[1]} BB на 1-м уровне`],
    [/^(\d+) players → (\d+) tables of (\d+)\. When (\d+) are left, they move to one final table\.$/, (m) => `${m[1]} игроков → ${m[2]} стола по ${m[3]}. Когда останется ${m[4]}, все пересядут за финальный стол.`],
    [/^(\d+) players → one table\.$/, (m) => `${m[1]} игроков → один стол.`],
    [/^Changed (\d+) fields?\.$/, (m) => `Изменено полей: ${m[1]}.`],
    [/^Level (\d+): ante (.+) is less than 1\/10 of BB — that's fine, just checking it's not a typo\.$/, (m) => `Уровень ${m[1]}: анте ${m[2]} меньше 1/10 BB — это нормально, просто проверь, что не опечатка.`],
    [/^Level (\d+): SB must be more than 0 and less than BB\.$/, (m) => `Уровень ${m[1]}: SB должен быть больше 0 и меньше BB.`],
    [/^Level (\d+): blinds go down\.$/, (m) => `Уровень ${m[1]}: блайнды уменьшаются.`],
    [/^(\d+) × (\d+) min$/, (m) => `${m[1]} × ${m[2]} мин`],
    [/^(\d+) min$/, (m) => `${m[1]} мин`],
    [/^(\d+) × (\d+) sec$/, (m) => `${m[1]} × ${m[2]} с`],
    [/^(\d+) sec$/, (m) => `${m[1]} с`],
    [/^to level (\d+) · (.+)$/, (m) => `до ур. ${m[1]} · ${m[2].replace("to level", "до ур.").replace(/^no$/, "нет")}`],
    [/^no · (.+)$/, (m) => `нет · ${m[1].replace("to level", "до ур.").replace(/^no$/, "нет")}`],
    [/^level (\d+)$/, (m) => `уровень ${m[1]}`],
    [/^(Hold'em|Omaha), (\d) per table$/, (m) => `${m[1]}, ${m[2]} за столом`],
    [/^(\d+) pts \+ 🏆$/, (m) => `${m[1]} очков + 🏆`],
    [/^(\d+) pts( 🏆)?$/, (m) => `${m[1]} очков${m[2] || ""}`],
    [/^(Hold'em|Omaha) · (.+) chips · (\d+)-(min|sec) levels(.*)$/, (m) => `${m[1]} · ${m[2]} фишек · уровни по ${m[3]} ${m[4] === "min" ? "мин" : "с"}` +
      m[5].replace(/ · ante from the start/, " · анте с первого уровня").replace(/ · ante from level (\d+)/, " · анте с ур. $1").replace(/ · rebuys to level (\d+)/, " · ребаи до ур. $1").replace(" · test", " · пробный")],
    [/^Welcome back, (.+)!$/, (m) => `С возвращением, ${m[1]}!`],
    [/^(.+) won the tournament (.+) and ([$€][\d,.]+)$/, (m) => `${m[1]} выиграл турнир ${m[2]} и ${m[3]}`],
    [/^(.+) won the tournament (.+)$/, (m) => `${m[1]} выиграл турнир ${m[2]}`],
    [/^(.+) is waiting for an opponent$/, (m) => `${m[1]} ждёт соперника`],
    [/^(.+) is waiting — needs 1 more$/, (m) => `${m[1]} ждёт — нужен ещё 1`],
    [/^(\d+) playing$/, (m) => `${m[1]} играют`],
    // Le Diddy
    [/^(\d+) free spins$/, (m) => ruN(m[1], "бесплатный спин", "бесплатных спина", "бесплатных спинов")],
    [/^Free spin (\d+) \/ (\d+)$/, (m) => `Бесплатный спин ${m[1]} / ${m[2]}`],
    [/^(\d+) scatters$/, (m) => `${m[1]} scatter`],
    [/^Max win ([\d,]+)×$/, (m) => `Макс. выигрыш ${m[1]}×`],
    [/^(\d+)× bet$/, (m) => `${m[1]}× ставки`],
    [/^(\d+) spins$/, (m) => ruN(m[1], "спин", "спина", "спинов")],
    [/^1 spin$/, () => "1 спин"],
    [/^98% return to player for every way to play\. Max win ([\d,]+)× the bet\.$/, (m) => `98% возврата игроку при любом способе игры. Макс. выигрыш ${m[1]}× ставки.`],
    [/^([\d,]+) spins · bet Đ ([\d,]+)$/, (m) => `${ruN(m[1], "спин", "спина", "спинов")} · ставки Đ ${m[2]}`],
    // Diddy Rush
    [/^(\d+)% · (\d+) lanes$/, (m) => `${m[1]}% · ${ruN(m[2], "полоса", "полосы", "полос")}`],
    [/^(\w+) · (\d+) lanes$/, (m) => `${T(m[1])} · ${ruN(m[2], "полоса", "полосы", "полос")}`],
    [/^(\d+) lanes? · ([\d.]+×)$/, (m) => `${ruN(m[1], "полоса", "полосы", "полос")} · ${m[2]}`],
    [/^up to ([\d.]+×)$/, (m) => `до ${m[1]}`],
    [/^min ([\d,]+)$/, (m) => `мин. ${m[1]}`],
    [/^next ([\d.]+×)$/, (m) => `дальше ${m[1]}`],
    [/^Lane (\d+) \/ (\d+)$/, (m) => `Полоса ${m[1]} / ${m[2]}`],
    [/^Lane (\d+)$/, (m) => `Полоса ${m[1]}`],
    [/^hit on lane (\d+)$/, (m) => `сбили на полосе ${m[1]}`],
    [/^(\d+) runs$/, (m) => ruN(m[1], "забег", "забега", "забегов")],
    [/^The smallest bet is ([\d,]+)\.$/, (m) => `Самая маленькая ставка — ${m[1]}.`],
    [/^Welcome back — you're on lane (\d+)\.$/, (m) => `С возвращением — ты на полосе ${m[1]}.`],
    [/^✓ Fair: car on lane (\d+)\.$/, (m) => `✓ Честно: машина на полосе ${m[1]}.`],
    [/^✓ Fair: no car on any lane\.$/, () => "✓ Честно: машины не было ни на одной полосе."],
    [/^✗ The seeds give a car on lane (\d+), the server said (\d+)\.$/, (m) => `✗ По секретам машина на полосе ${m[1]}, а сервер сказал ${m[2]}.`],
    [/^(\d+) live$/, (m) => `${m[1]} уже работает`],
    [/^(\d+) games? live$/, (m) => `${ruN(m[1], "игра", "игры", "игр")} ${+m[1] % 10 === 1 && +m[1] % 100 !== 11 ? "работает" : "работают"}`],   // NDP Originals: «2 игры работают»
    [/^(\d+) live · (\d+) coming soon$/, (m) => `${m[1]} уже ${+m[1] % 10 === 1 && +m[1] % 100 !== 11 ? "работает" : "работают"} · ${m[2]} скоро`],     // NDP Originals: «2 уже работают»
    [/^(.+) is coming soon\.$/, (m) => `${m[1]} скоро будет.`],
    [/^playing · (\d+) tables$/, (m) => `играет · ${ruN(m[1], "стол", "стола", "столов")}`],   // «Кто где»: у себя
    [/^(.+) tables$/, (m) => `${m[1]} — столы`],
    [/^playing · (.+)$/, (m) => `играет · ${T(m[1])}`],
    [/^sitting out · (.+)$/, (m) => `отошёл · ${T(m[1])}`],
    [/^watching · (.+)$/, (m) => `смотрит · ${m[1]}`],
    [/^Go to (.+)$/, (m) => `Перейти: ${m[1]}`],
    [/^· just you$/, () => "· только ты"],
    [/^(.+) · table (\d+)$/, (m) => `${m[1]} · стол ${m[2]}`],
    [/^· table (\d+)$/, (m) => `· стол ${m[1]}`],
    [/^(\d+) tables · (\d+) playing · you pick the buy-in when you sit$/, (m) => `${m[1]} столов · играют ${m[2]} · бай-ин выбираешь, когда садишься`],
    [/^(.+) · 2 boards$/, (m) => `${m[1]} · 2 доски`], [/^from (\d+k?)$/, (m) => `от ${m[1]}`], [/^buy-in (.+)$/, (m) => `бай-ин ${m[1]}`],
    [/^([\d,]+\/[\d,]+) · bomb (\d+) BB$/, (m) => `${m[1]} · бомб ${m[2]} BB`],
    [/^bomb (\d+) BB$/, (m) => `бомб ${m[1]} BB`],
    [/^· since (.+)$/, (m) => `· с ${m[1]}`],
    [/^⚠ Only (\d+) hands — numbers are rough until ~100\.$/, (m) => `⚠ Всего ${m[1]} раздач — до ~100 цифры примерные.`],
    [/^(.+): (.+) \((\d+) \/ (\d+)\)$/, (m) => (RU[`${m[1]}: ${m[2]}`] ? `${RU[`${m[1]}: ${m[2]}`]} (${m[3]} / ${m[4]})` : null)],   // подсказка цифры с «3 / 12»
    [/^⏰ Your turn — (.+)$/, (m) => `⏰ Твой ход — ${T(m[1])}`],                    // мигающий заголовок вкладки
    [/^(.+) — NoDiddyPoker$/, (m) => m[1].replace(/ · table (\d+)/, " · стол $1").replace(" · next hand ", " · со следующей раздачи ")      // заголовок окна стола:
      .replace(" · bomb pot ", " · бомб-пот ").replace(" · double board", " · две доски") + " — NoDiddyPoker"],                     // название не переводим
    [/^The tournament can't continue: (.+)$/, (m) => `Турнир не может продолжиться: ${m[1]}`],
    [/^🖥 app ([\d.]+)$/, (m) => `🖥 программа ${m[1]}`],
    [/^(.+) has no chips left and leaves the table\.$/, (m) => `${m[1]}: фишки кончились — выходит из-за стола.`],
    [/^Too similar to the nickname (.+)\. Pick another one\.$/, (m) => `Слишком похож на ник ${m[1]}. Выбери другой.`],          // «$25 NLH #1 · table 1» (название турнира не трогаем)
    [/^· you are #(\d+)$/, (m) => `· ты №${m[1]}`],
    [/^Full table( \((\d+)\))? →$/, (m) => `Вся таблица${m[1] || ""} →`],
    [/^since (.+)$/, (m) => `с ${T(m[1])}`],
    [/^(.+) — profile menu$/, (m) => `${m[1]} — меню профиля`],
    [/^(.+) \((\d+) seats\) is empty — for when (.+) fills up\.$/, (m) => `${m[1]} (${m[2]} мест) пуст — на случай, когда заполнится ${m[3]}.`],
    [/^(.+) \((\d+) seats\) is empty\.$/, (m) => `${m[1]} (${m[2]} мест) пуст.`],
    [/^Seats you at the busiest table with a free seat — now$/, () => "Посадит за самый людный стол со свободным местом — сейчас это"],
    [/^\((\d+) playing, (\d+) free\)\.$/, (m) => `(играют ${m[1]}, свободно ${m[2]}).`],
    [/^Nobody is playing yet — start a game at$/, () => "Пока никто не играет — начни игру за столом"],
    [/^(.+) · (\d+) seats$/, (m) => `${m[1]} · ${m[2]} мест`],
    [/^(.+) · 1 vs 1$/, (m) => `${m[1]} · 1 на 1`],
    [/^· buy-in (.+)$/, (m) => `· бай-ин ${m[1]}`],
    [/^buy-in from (.+)$/, (m) => `бай-ин от ${m[1]}`],
    [/^(.+\.) · blinds (\d[\d,]*\/\d[\d,]*)$/, (m) => `${T(m[1])} · блайнды ${m[2]}`],
    [/^Delete message from (.+)$/, (m) => `Удалить сообщение от ${m[1]}`],
    [/^joined (\S+)( · seen (.+))?$/, (m) => `с ${m[1]}` + (m[2] ? ` · был ${T(m[3])}` : "")],
    [/^just now$/, () => "только что"],
    [/^(\d+) min ago$/, (m) => `${m[1]} мин назад`],
    [/^(\d+) h ago$/, (m) => `${m[1]} ч назад`],
    [/^(\d+) days ago$/, (m) => `${m[1]} дн назад`],
    [/^· (\d+)$/, (m) => `· ${m[1]}`],
    [/^Reset the password of (.+)\? They get a new temporary password and are logged out everywhere\.$/,
      (m) => `Сбросить пароль игроку ${m[1]}? Он получит новый временный пароль, и его выкинет со всех устройств.`],
    [/^New password for (.+) — send it to them\. They can change it in their profile\.$/,
      (m) => `Новый пароль для ${m[1]} — отправь ему. Сменить его можно в профиле.`],
    [/^Delete the account (.+)\? Their stats and photo are deleted too\. This can't be undone\.$/,
      (m) => `Удалить аккаунт ${m[1]}? Статистика и фото тоже удалятся. Отменить нельзя.`],
    [/^(.+) deleted\.$/, (m) => `${m[1]} удалён.`],
    [/^⬆ New version on GitHub · (\d+) changes?$/, (m) => `⬆ Новая версия на GitHub · изменений: ${m[1]}`],
    [/^⏳ Updating to (\w+) as soon as the tables are empty \((.+) seated now\)…$/, (m) => `⏳ Обновлю до ${m[1]}, как только столы опустеют (сейчас сидят: ${m[2]})…`],
    [/^⚙ Installing (\w+)…$/, (m) => `⚙ Ставлю ${m[1]}…`],
    [/^✓ Site is up to date · version (\w+)$/, (m) => `✓ На сайте последняя версия · ${m[1]}`],
    [/^✓ Updated to (\w+)\. \((.+)\)$/, (m) => `✓ Обновлено до ${m[1]}. (${T(m[2])})`],
    // стол
    [/^All (\d+) seats are taken\. You can watch the game\.$/, (m) => `Все ${m[1]} мест заняты. Можно смотреть игру.`],
    [/^You will sit as "(.+)"\.$/, (m) => `Ты сядешь как «${m[1]}».`],
    [/^Minimum (.+)\. Blinds (.+)\.$/, (m) => `Минимум ${m[1]}. Блайнды ${m[2]}.`],
    [/^Blinds (.+)\.$/, (m) => `Блайнды ${m[1]}.`],
    [/^Minimum buy-in (.+)$/, (m) => `Минимальный бай-ин ${m[1]}`],
    [/^Minimum (.+) chips\.$/, (m) => `Минимум ${m[1]} фишек.`],
    [/^Maximum (.+) chips\.$/, (m) => `Максимум ${m[1]} фишек.`],
    [/^Minimum (.+)$/, (m) => `Минимум ${m[1]}`],
    [/^Choose (.+) chips\.$/, (m) => `Выбери ${m[1]} фишек.`],
    [/^All (\d+) seats are taken\.$/, (m) => `Все ${m[1]} мест заняты.`],
    [/^You are already sitting at (.+)\. Leave that table first\.$/, (m) => `Ты уже сидишь за столом ${m[1]}. Сначала выйди из-за него.`],
    [/^Hand #(\d+)$/, (m) => `Раздача №${m[1]}`],
    [/^— Hand #(\d+) —$/, (m) => `— Раздача №${m[1]} —`],
    [new RegExp(`^Pot ${A}$`), (m) => `Банк ${m[1]}`],
    [/^Side (\d+)$/, (m) => `Побочный ${m[1]}`],
    [new RegExp(`^(\\d\\d:\\d\\d) · pot ${A}$`), (m) => `${m[1]} · банк ${m[2]}`],
    [new RegExp(`^(.+) · blinds ${A}/${A} · pot ${A}$`), (m) => `${T(m[1])} · блайнды ${m[2]}/${m[3]} · банк ${m[4]}`],
    [new RegExp(`^left · ${A}$`), (m) => `ушёл · ${m[1]}`],
    [/^rebuying… (\d+)s$/, (m) => `докупается… ${m[1]} с`],
    [/^(.+) lost with (\d+)%$/, (m) => `${m[1]} проиграл с ${m[2]}%`],
    [/^next hand (.+)$/, (m) => `со следующей раздачи ${m[1]}`],
    [/^Next hand: (.+)$/, (m) => `Со следующей раздачи: ${m[1]}`],
    [/^Time bank: (\d+)s left \(preflop\)$/, (m) => `Запас времени: ${m[1]} с (префлоп)`],
    [/^Time bank: (\d+)s left for the flop, turn and river$/, (m) => `Запас времени: ${m[1]} с на флоп, тёрн и ривер`],
    [/^Can no longer win on board (\d)$/, (m) => `Уже не может выиграть на доске ${m[1]}`],
    [/^Chance to win half the pot on board (\d): (.+)$/, (m) => `Шанс выиграть половину банка на доске ${m[1]}: ${m[2]}`],
    [/^Chance to win the pot: (.+)$/, (m) => `Шанс выиграть банк: ${m[1]}`],
    [/^(.+) \d+\/\d+ — NoDiddyPoker$/, null],          // заголовок вкладки: название стола не переводим
    [new RegExp(`^Returned ${A}$`), (m) => `Вернули ${m[1]}`],
    [new RegExp(`^(.+): uncalled ${A} returned\\.$`), (m) => `${m[1]}: неуравненные ${m[2]} вернулись.`],
    [new RegExp(`^(.+) takes the pot ${A}\\.?$`), (m) => `${m[1]} забирает банк ${m[2]}`],
    [new RegExp(`^(.+) gets back ${A}$`), (m) => `${m[1]} получает обратно ${m[2]}`],
    [new RegExp(`^(Pot|Main pot|Side pot \\d+) ${A}: (.+) wins — no one else left$`), (m) => `${potName(m[1])} ${m[2]}: ${m[3]} забирает — больше никого не осталось`],
    // итог банка: «Board 1 · Main pot 1,500: Petya and Dima split — Flush»
    [new RegExp(`^(Board ([12]) · )?(Pot|Main pot|Side pot \\d+) ${A}: (.+) (wins|split) — (.+)$`),
      (m) => `${m[1] ? `Доска ${m[2]} · ` : ""}${potName(m[3])} ${m[4]}: ${m[5].replace(/ and /g, " и ")} ${m[6] === "wins" ? "выигрывает" : "делят"} — ${hand(m[7])}`],
    [/^(.+) sits down with (.+)\.$/, (m) => `${m[1]} садится с ${m[2]}.`],
    [/^Reshuffle: no seed from (.+)\.$/, (m) => `Мешаем заново: нет секрета от ${m[1]}.`],
    [/^(.+) leaves the table \((.+)\)\.$/, (m) => `${m[1]} выходит из-за стола (${m[2]}).`],
    [/^(.+) rebuys (.+)\.$/, (m) => `${m[1]} докупается на ${m[2]}.`],
    [/^(.+) shows (.+)\.$/, (m) => `${m[1]} показывает ${m[2]}.`],
    [/^(.+) starts a new results count\.$/, (m) => `${m[1]} начинает подсчёт заново.`],
    [/^Bad beat! (.+) loses with (\d+)%\.$/, (m) => `Bad beat! ${m[1]} проигрывает с ${m[2]}%.`],
    [/^(.+) uses the time bank \((\d+)s left\)\.$/, (m) => `${m[1]} берёт запас времени (осталось ${m[2]} с).`],
    [/^(.+) did not come back from the lobby and sits out\.$/, (m) => `${m[1]} не вернулся из лобби и пропускает раздачи.`],
    [/^(.+) missed two turns and sits out\.$/, (m) => `${m[1]} пропустил два хода и пропускает раздачи.`],
    [/^(.+) left the website and leaves the table\.$/, (m) => `${m[1]} ушёл с сайта и вышел из-за стола.`],
    [/^(.+) closed the table window and leaves the table\.$/, (m) => `${m[1]} закрыл окно стола и вышел из-за стола.`],
    [/^(.+) closed the table window and sits out\.$/, (m) => `${m[1]} закрыл окно стола и пропускает раздачи.`],
    [/^(.+) \(time\)$/, (m) => `${T(m[1])} (время)`],
    // All-in or Fold: метка стола, строка над кнопками, автодокупка
    [/^(\S+) · stack (\S+) \((\S+) BB\) · auto rebuy$/, (m) => `${m[1]} · стек ${m[2]} (${m[3]} BB) · автодокупка`],
    [/^is all-in: (.+)$/, (m) => `— All-in ${m[1]}`],
    [/^Rebuy \+(.+)$/, (m) => `Докупка +${m[1]}`],
    [/^Everyone sits with (\S+) \((\S+) BB\)\.$/, (m) => `Все садятся с ${m[1]} (${m[2]} BB).`],
    [/^Below (\S+) before a hand — topped back up\. Win more — you keep it\.$/, (m) => `Меньше ${m[1]} перед раздачей — стек снова ${m[1]}. Выиграл больше — твоё.`],
    [/^(· )?stack (\S+) \((\S+) BB\) · auto rebuy$/, (m) => `${m[1] || ""}стек ${m[2]} (${m[3]} BB) · автодокупка`],
    [/^stack (\S+) · auto rebuy$/, (m) => `стек ${m[1]} · автодокупка`],
    [/^from (\S+) BB$/, (m) => `от ${m[1]} BB`],
    [/^(\S+) · buy-in (\S+)$/, (m) => `${m[1]} · бай-ин ${m[2]}`],
    // баланс Đ
    [/^Free ([\d,]+) play chips every hour$/, (m) => `Бесплатно ${m[1]} фишек каждый час`],
    [/^Next ([\d,]+) in (\d+:\d\d)$/, (m) => `Следующие ${m[1]} через ${m[2]}`],
    [/^Balance ([\d,]+)$/, (m) => `Баланс ${m[1]}`],
    [/^(\d+) tables? · (\d+) playing · buy-in from your balance$/, (m) => `${m[1]} столов · играют ${m[2]} · бай-ин с баланса`],
    [/^in (\d+:\d\d)$/, (m) => `через ${m[1]}`],
    [/^Balance$/, () => "Баланс"],
    [/^Not enough balance: this buy-in is ([\d,]+)\.$/, (m) => `Не хватает баланса: бай-ин ${m[1]}.`],
    [/^Not enough balance: this rebuy is ([\d,]+)\.$/, (m) => `Не хватает баланса: докупка ${m[1]}.`],
    [/^(.+) can't top up: not enough balance\. Sitting out\.$/, (m) => `${m[1]}: не хватает баланса на долив — пропускает раздачи.`],
    [/^Below (.+?) at the start of a hand — topped back up to (.+?) from your balance\. Win more — you keep it\.$/,
      (m) => `Меньше ${m[1]} перед раздачей — стек снова ${m[2]} (с баланса). Выиграл больше — остаётся у тебя.`],
    [/^Below (\S+) before a hand — topped back up from your balance\. Win more — you keep it\.$/, (m) => `Меньше ${m[1]} перед раздачей — доливаем до ${m[1]} с баланса. Выиграл больше — твоё.`],
    [/^Too early: next free chips in (\d+:\d\d)\.$/, (m) => `Рано: следующие бесплатные фишки через ${m[1]}.`],
    [/^(.+) tops up (.+) to (.+)\.$/, (m) => `${m[1]}: докупка ${m[2]} до ${m[3]}.`],
    [/^(.+ \/ .+)$/, (m) => (m[1].split(" / ").every((x) => RU[x]) ? hand(m[1]) : null)],   // «Two pair / Pair» — и из нескольких слов   // «Flush / Two pair»
  ];

  // Перевод одной строки (вокруг — пробелы как были). Неизвестное остаётся по-английски.
  function T(s) {
    if (lang !== "ru" || s == null) return s;
    s = String(s);
    if (!/[A-Za-z]/.test(s)) return s;
    const m = /^(\s*)([\s\S]*?)(\s*)$/.exec(s);
    const core = m[2];
    let out = RU[core];
    if (out === undefined) {
      for (const [re, fn] of PATTERNS) {
        const r = re.exec(core);
        if (r) { out = fn ? fn(r) : core; if (out != null) break; }
      }
    }
    const pre = /^(: |🏆 |⚠ )/.exec(core);                      // «: Call 100», «🏆 Pot …», «⚠ Level 3: …» — перевести хвост
    if (out == null && pre) {
      const tail = T(core.slice(pre[1].length));
      if (tail !== core.slice(pre[1].length)) out = pre[1] + tail;
    }
    return out == null ? s : m[1] + out + m[3];
  }

  // ---------- перевод того, что на экране ----------
  const ATTRS = ["placeholder", "title", "aria-label"];
  const orig = new WeakMap();          // текстовый узел -> {en, shown}
  const origAttr = new WeakMap();      // элемент -> {attr: {en, shown}}
  const skip = (node) => {
    const elm = node.nodeType === 1 ? node : node.parentElement;
    return !elm || Boolean(elm.closest("[data-notr], script, style, textarea, input"));
  };
  function doText(node) {
    if (skip(node)) return;
    let rec = orig.get(node);
    if (!rec || node.data !== rec.shown) { rec = { en: node.data, shown: node.data }; orig.set(node, rec); }   // текст поменяла страница
    const want = lang === "ru" ? T(rec.en) : rec.en;
    if (node.data !== want) node.data = want;
    rec.shown = want;
  }
  function doAttrs(elm) {
    if (elm.nodeType !== 1 || elm.closest("[data-notr]")) return;
    let recs = origAttr.get(elm);
    for (const a of ATTRS) {
      if (!elm.hasAttribute(a)) continue;
      if (!recs) { recs = {}; origAttr.set(elm, recs); }
      const v = elm.getAttribute(a);
      let rec = recs[a];
      if (!rec || v !== rec.shown) { rec = { en: v, shown: v }; recs[a] = rec; }
      const want = lang === "ru" ? T(rec.en) : rec.en;
      if (v !== want) elm.setAttribute(a, want);
      rec.shown = want;
    }
  }
  function walk(root) {
    if (root.nodeType === 3) { doText(root); return; }
    if (root.nodeType !== 1) return;
    doAttrs(root);                     // подсказки у полей ввода тоже переводим
    if (skip(root)) return;
    const it = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    let n;
    while ((n = it.nextNode())) n.nodeType === 3 ? doText(n) : doAttrs(n);
  }
  let busy = false;
  const observer = new MutationObserver((list) => {
    if (busy) return;
    busy = true;
    try {
      for (const m of list) {
        if (m.type === "characterData") doText(m.target);
        else if (m.type === "attributes") doAttrs(m.target);
        else m.addedNodes.forEach(walk);
      }
      observer.takeRecords();          // наши собственные правки — не обрабатывать второй раз
    } finally { busy = false; }
  });
  function translateTitle() {
    const t = document.querySelector("title");
    if (!t) return;
    if (t.dataset.en === undefined || (t.textContent !== t.dataset.shown)) t.dataset.en = t.textContent;
    const want = lang === "ru" ? T(t.dataset.en) : t.dataset.en;
    if (t.textContent !== want) t.textContent = want;
    t.dataset.shown = want;
  }
  function start() {
    busy = true;
    walk(document.body);
    translateTitle();
    busy = false;
    observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    const tObs = new MutationObserver(translateTitle);
    const t = document.querySelector("title");
    if (t) tObs.observe(t, { childList: true, characterData: true, subtree: true });
    mountSwitch();
  }

  // ---------- кнопка EN / RU ----------
  function mountSwitch() {
    const spot = document.getElementById("langspot");
    if (!spot) return;
    const box = document.createElement("div");
    box.className = "langsw";
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", "Language");
    for (const code of ["en", "ru"]) {
      const b = document.createElement("button");
      b.type = "button";
      b.dataset.lang = code;
      b.textContent = code.toUpperCase();
      b.setAttribute("data-notr", "");
      b.title = code === "en" ? "English" : "Русский";
      b.onclick = () => setLang(code);
      box.append(b);
    }
    spot.replaceChildren(box);
    paintSwitch();
  }
  function paintSwitch() {
    document.querySelectorAll(".langsw button").forEach((b) => {
      const on = b.dataset.lang === lang;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  let channel = null;
  try { channel = new BroadcastChannel("poker-lang"); } catch (e) { /* старый браузер — хватит события storage */ }
  function setLang(code, tell = true) {
    code = code === "ru" ? "ru" : "en";
    if (code === lang && !tell) return;
    lang = code;
    try { localStorage.setItem(KEY, lang); } catch (e) {}
    if (tell && channel) channel.postMessage(lang);     // другие вкладки и окна столов этого браузера / программы
    document.documentElement.lang = lang;
    busy = true;
    walk(document.body);
    translateTitle();
    observer.takeRecords();
    busy = false;
    paintSwitch();
  }

  // Язык сменили в лобби (другая вкладка или окно) — переключиться здесь же
  window.addEventListener("storage", (e) => { if (e.key === KEY && e.newValue) setLang(e.newValue, false); });
  if (channel) channel.onmessage = (e) => setLang(e.data, false);

  document.documentElement.lang = lang;
  window.T = T;                         // для текстов вне страницы (заголовок вкладки и т.п.)
  window.i18n = { T, setLang, get lang() { return lang; } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
