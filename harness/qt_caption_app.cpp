// Minimal Qt Widgets app with a native Windows caption.
//
// On Windows 11 Qt draws the caption buttons itself; hovering them can make
// Windows create a 'MicrosoftWindowsTooltip' window inside this process.
// The probe drives the mouse over that button and reports what appears.

#include <QApplication>
#include <QWidget>
#include <QVBoxLayout>
#include <QLabel>
#include <QTimer>

#include <cstdio>

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    QWidget window;
    window.setWindowTitle(QStringLiteral("TkmQtCaptionProbe"));
    auto *layout = new QVBoxLayout(&window);
    layout->addWidget(new QLabel(QStringLiteral("caption probe")));
    window.resize(700, 480);
    window.show();

    QTimer::singleShot(120000, &app, &QCoreApplication::quit);
    std::printf("QT_APP_WINDOW=0x%llx\n",
        static_cast<unsigned long long>(reinterpret_cast<quintptr>(window.winId())));
    std::fflush(stdout);
    return app.exec();
}
