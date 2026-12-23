#include <QGuiApplication>
#include <QQuickView>
#include <QScopedPointer>
#include <QtQml>

#include <sailfishapp.h>

#include "burpifinder.h"
#include "downloader.h"

int main(int argc, char *argv[])
{
    QScopedPointer<QGuiApplication> app(SailfishApp::application(argc, argv));
    app->setApplicationVersion(QStringLiteral(BURPI_VERSION));

    qmlRegisterType<BurPiFinder>("harbour.burpi", 1, 0, "BurPiFinder");
    qmlRegisterType<Downloader>("harbour.burpi", 1, 0, "Downloader");

    QScopedPointer<QQuickView> view(SailfishApp::createView());
    view->setSource(SailfishApp::pathToMainQml());
    view->show();
    return app->exec();
}
