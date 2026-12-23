TARGET = harbour-burpi

CONFIG += sailfishapp c++11
QT += network

HEADERS += src/burpifinder.h src/downloader.h
SOURCES += src/main.cpp src/burpifinder.cpp src/downloader.cpp

# rpm/harbour-burpi.spec passes BurPi's own version, from burpi/__init__.py (see build.sh).
isEmpty(BURPI_VERSION): BURPI_VERSION = dev
DEFINES += BURPI_VERSION=\\\"$$BURPI_VERSION\\\"

# sailfishapp installs qml/, harbour-burpi.desktop and icons/<size>/harbour-burpi.png.
SAILFISHAPP_ICONS = 86x86 108x108 128x128 172x172

DISTFILES += qml/harbour-burpi.qml qml/*.qml qml/pages/*.qml qml/cover/*.qml qml/js/*.js \
    rpm/harbour-burpi.spec harbour-burpi.desktop build.sh
