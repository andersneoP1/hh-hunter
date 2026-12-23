# Компоненты portable-версии

Программа HH Hunter распространяется по MIT. В сборку входят немодифицированные динамические библиотеки Qt, PySide6 Essentials и Shiboken 6.8.3, используемые на условиях GNU LGPL v3. Тексты LGPL и GPL находятся в этой папке.

Библиотеки можно заменить совместимыми сборками в распакованном каталоге `_internal`, сохранив архитектуру x64, ABI и структуру путей. Разрешены модификация и обратная разработка для отладки таких изменений. Для пересборки доступны [исходники клиента](https://github.com/andersneoP1/hh-hunter), [исходники Qt 6.8.3](https://download.qt.io/archive/qt/6.8/6.8.3/single/) и [Qt for Python 6.8.3](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.8.3). Информация о сторонних компонентах приведена в [документации Qt](https://doc.qt.io/qt-6/licenses-used-in-qt.html).

Исходные тексты лицензий Qt получены из [qtbase 6.8.3](https://github.com/qt/qtbase/tree/v6.8.3/LICENSES). Во время сборки добавляются список версий, тексты лицензий из установленных пакетов и лицензия Python. PyInstaller используется с исключением для распространения собранных программ. Ollama и веса моделей не распространяются с приложением.

Python-клиент [API Anything](https://github.com/goodnight000/api-anything) распространяется по MIT. Node runtime API Anything 0.8.0 устанавливается отдельно в пользовательский каталог и в ZIP не входит.
