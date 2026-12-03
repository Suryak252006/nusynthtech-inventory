from database_reports import export_level1


if __name__ == "__main__":
    for report in export_level1():
        print("Exported {}".format(report))
