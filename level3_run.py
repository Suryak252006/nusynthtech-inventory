from database_reports import export_level3


if __name__ == "__main__":
    for report in export_level3():
        print("Exported {}".format(report))
